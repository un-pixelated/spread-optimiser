# Defensive optimiser for Pokémon Champions
# Uses @smogon/calc via bridge.js for damage calculation

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    ROOT_DIR,
    OUTPUTS_FILE,
    calc_damage,
    calc_hp,
    clamp_boost,
    build_defender,
    budget_cap,
    iter_spreads,
    build_field,
    check_status,
    set_overrides,
    check_prior_damage,
    chip_pct,
    prior_damage,
    check_boosted_stat,
    check_other_sp,
    check_survive_rolls,
    TOTAL_CAP,
    meets_survival,
    survival_lines,
    turn_odds,
    check_hits,
    check_sp_cap,
    VALID_NATURES,
)

import config

# ── tuner ────────────────────────────────────────────────
# Among all spreads whose damage % is within `tolerance` pp of the
# optimum, pick the one that maximises the prioritised stat's SP.
# Ties broken by maximising the other stat. If `tolerance` is omitted,
# skip the near-optimal filter entirely and instead maximise the
# prioritised stat's SP among only the spreads that survive the hit
# (at least `survive_rolls` of its 16 damage rolls).


def tune(
    results: list[dict],  # evaluate() rows
    def_stat: str,
    priority: str,  # 'hp' or def_stat
    tolerance: float | None,  # percentage points, e.g. 0.5 means ±0.5%; or None
    survive_rolls: int,
) -> dict | None:
    if not results:
        return None

    if tolerance is None:
        candidates = [r for r in results if meets_survival(r["odds"], survive_rolls)]
    else:
        best_pct = min(r["damage_dealt"] for r in results) * 100
        threshold = best_pct + tolerance  # we accept up to this % damage
        candidates = [r for r in results if r["damage_dealt"] * 100 <= threshold]

    if not candidates:
        return None

    if priority == "hp":
        return max(candidates, key=lambda r: (r["HP_SP"], r[f"{def_stat}_SP"]))
    else:
        return max(candidates, key=lambda r: (r[f"{def_stat}_SP"], r["HP_SP"]))


def evaluate(parsed, nature, spread, deltas) -> dict:
    """One sweep row: the attack's max roll against `spread`, keyed HP_SP /
    <stat>_SP / delta_hp / delta_<stat> (shared with survive.py)."""
    def_stat = parsed["defensive_stat"]
    defender = build_defender(
        parsed, nature, spread, def_stat, parsed["defender_boost"]
    )
    result = calc_damage(parsed["attacker"], defender, parsed["move"], parsed["field"])
    HP = calc_hp(result["defenderBaseHp"], spread["hp"])
    DMG = result["max"]
    row = {
        "HP_SP": spread["hp"],
        f"{def_stat}_SP": spread[def_stat],
        "delta_hp": deltas["hp"],
        f"delta_{def_stat}": deltas[def_stat],
        "damage_dealt": DMG / HP,
        "DMG": DMG,
        "HP": HP,
        "desc": result["desc"],
    }
    row["chip"] = prior_damage(HP, parsed["prior_damage_pct"])
    row["hits"] = parsed["hits"]
    row["odds"], row["effects"] = turn_odds(
        parsed, result["rolls"], HP, row["chip"], result
    )
    return row


def spread_line(row, def_stat, suffix="") -> str:
    stat = def_stat.upper()
    return (
        f"  Spread:  {row['HP_SP']} HP / {row[f'{def_stat}_SP']} {stat}"
        f"  (+{row['delta_hp']} HP / +{row[f'delta_{def_stat}']} {stat}{suffix})"
    )


def print_optimal(optimal, def_stat, survive_rolls):
    minimum_dealt = optimal["damage_dealt"]
    print()
    print("OPTIMAL")
    print(spread_line(optimal, def_stat))
    print(
        f"  Damage:  {optimal['DMG']} / {optimal['HP']} HP"
        f"  ({minimum_dealt * 100:.1f}% dealt,"
        f" {(1 - minimum_dealt) * 100 - chip_pct(optimal):.1f}% remaining)"
    )
    for line in survival_lines(optimal, survive_rolls):
        print(line)
    print(f"  Desc:    {optimal['desc']}")


def print_tuned(rows, optimal, def_stat, tuner, survive_rolls):
    priority = tuner["priority"]  # 'hp' or def_stat
    tolerance = tuner.get("tolerance")  # percentage points, optional

    tuned = tune(rows, def_stat, priority, tolerance, survive_rolls)

    print()
    if tolerance is None:
        among = "survivors"
        if survive_rolls < 16:
            among += f" of >= {survive_rolls}/16 rolls"
        print(f"TUNED  (priority: {priority.upper()}, max SP among {among})")
    else:
        print(f"TUNED  (priority: {priority.upper()}, tolerance: +{tolerance}%)")

    if tuned is None:
        print(
            "  No surviving spread found in this budget."
            if tolerance is None
            else "  No spread found within tolerance."
        )
    elif tuned is optimal:
        print("  No different spread found — same as optimal.")
    else:
        t_pct = tuned["damage_dealt"] * 100
        sacrifice = t_pct - optimal["damage_dealt"] * 100

        print(spread_line(tuned, def_stat))
        print(
            f"  Damage:  {tuned['DMG']} / {tuned['HP']} HP"
            f"  ({t_pct:.1f}% dealt, {100 - t_pct - chip_pct(tuned):.1f}% remaining,"
            f" +{sacrifice:.2f}% vs optimal)"
        )
        for line in survival_lines(tuned, survive_rolls):
            print(line)
        print(f"  Desc:    {tuned['desc']}")


def optimise(
    parsed: dict,
    nature: str,
    primary: bool = True,  # writes outputs.txt; False for comparison-only runs
) -> float | None:
    def_stat = parsed["defensive_stat"]
    existing_hp, existing_def = parsed["existing_hp"], parsed["existing_def"]

    # Spread enumeration + the 32/stat and 66-total caps live in iter_spreads;
    # this branch tracks only HP + def_stat, so budget_cap's 64 (2 x 32) ceiling
    # already keeps the total under 66. The user may forget to reduce the budget
    # after adding existing SPs -- budget_cap spends only what still fits.
    existing = {"hp": existing_hp, def_stat: existing_def}
    fixed = sum(parsed["fixed_sp"].values())
    cap = budget_cap(existing_hp + existing_def, parsed["budget"], 64, fixed)
    rows = [
        evaluate(parsed, nature, spread, deltas)
        for spread, deltas in iter_spreads(existing, [def_stat], cap, fixed)
    ]

    if primary:
        OUTPUTS_FILE.write_text(
            "".join(
                f"+{r['delta_hp']:>2} HP / +{r[f'delta_{def_stat}']:>2} {def_stat.upper()}  "
                f"(totals {r['HP_SP']}/{r[f'{def_stat}_SP']}) -> {r['damage_dealt'] * 100:.2f}%"
                f"  [{r['desc']}]\n"
                for r in rows
            )
        )

    if not rows:
        print(
            "No valid spread found — check your existing SPs / budget don't push either stat past 32."
        )
        return None

    # min() keeps the first of equal minima, same as a strict `<` scan
    optimal = min(rows, key=lambda r: r["damage_dealt"])
    print_optimal(optimal, def_stat, parsed["survive_rolls"])

    if parsed["tuner"]:
        print_tuned(rows, optimal, def_stat, parsed["tuner"], parsed["survive_rolls"])

    if primary:
        print()
        print(f"Sweep log: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")

    return optimal["damage_dealt"]


# Natures that boost the stat a move actually hits. Any nature in this table is
# equally "optimal" for this calculator: it only ever computes a single hit
# against DEF or SPD, so whichever stat each nature lowers (Atk/SpA/Speed/the
# other defensive stat) never factors into the damage math.
BEST_DEFENSIVE_NATURE = {"def": "Bold", "spd": "Calm"}


def resolve_defender_natures(defender_nature, defensive_stat):
    """Returns [(nature, label, primary), ...] to run.

    If defender_nature is None: auto-selected nature (primary, writes
    outputs.txt) plus a neutral "Serious" comparison pass. Otherwise: just
    the explicit nature, unlabeled (no banner printed), matching how this
    project always behaved before nature auto-selection existed.
    """
    if defender_nature is None:
        auto_nature = BEST_DEFENSIVE_NATURE[defensive_stat]
        return [
            (auto_nature, "auto-selected optimal nature", True),
            ("Serious", "neutral fallback, for comparison", False),
        ]
    return [(defender_nature, None, True)]


def parse_config() -> dict:
    assert config.ATTACKING_STAT in (
        "atk",
        "spa",
        "def",
        "spd",
    ), "config.ATTACKING_STAT must be 'atk', 'spa', 'def', or 'spd'"
    assert config.DEFENSIVE_STAT in (
        "def",
        "spd",
    ), "config.DEFENSIVE_STAT must be 'def' or 'spd'"
    # A pasted set (ATTACKER_SET / DEFENDER_SET) overrides the matching config
    # fields before anything is validated. The defender's HP/DEFENSIVE_STAT SP
    # are what's being optimised, so only its other stats are kept (as
    # DEFENDER_OTHER_SP).
    for prefix, sp_field, skip in [
        ("ATTACKER", "ATTACKER_SP", ()),
        ("DEFENDER", "DEFENDER_OTHER_SP", ("hp", config.DEFENSIVE_STAT)),
    ]:
        text = getattr(config, f"{prefix}_SET")
        if text:
            for field, value in set_overrides(text, skip).items():
                target = sp_field if field == "sp" else f"{prefix}_{field.upper()}"
                setattr(config, target, value)
    assert (
        config.ATTACKER_NATURE in VALID_NATURES
    ), f"config.ATTACKER_NATURE {config.ATTACKER_NATURE!r} is not a real nature"
    assert config.DEFENDER_NATURE is None or config.DEFENDER_NATURE in VALID_NATURES, (
        f"config.DEFENDER_NATURE {config.DEFENDER_NATURE!r} is not a real nature "
        '(use the Python value None, not the string "None", to auto-select one)'
    )
    if config.TUNER is not None:
        tracked = ["hp", config.DEFENSIVE_STAT]
        assert config.TUNER["priority"] in tracked, (
            f"config.TUNER['priority'] {config.TUNER['priority']!r} must be one of "
            f"{tracked} (HP or the DEFENSIVE_STAT being optimised)"
        )
    check_survive_rolls(config.SURVIVE_ROLLS)
    check_hits(config.HITS)
    check_prior_damage(config.PRIOR_DAMAGE_PCT)
    check_boosted_stat(
        config.ATTACKER_BOOSTED_STAT,
        config.ATTACKER_ABILITY,
        "config.ATTACKER_BOOSTED_STAT",
    )
    check_boosted_stat(
        config.DEFENDER_BOOSTED_STAT,
        config.DEFENDER_ABILITY,
        "config.DEFENDER_BOOSTED_STAT",
    )
    check_status(config.ATTACKER_STATUS, "config.ATTACKER_STATUS")
    check_status(config.DEFENDER_STATUS, "config.DEFENDER_STATUS")
    check_sp_cap(config.EXISTING_HP_SP, "config.EXISTING_HP_SP")
    check_sp_cap(config.EXISTING_DEF_SP, "config.EXISTING_DEF_SP")
    other_defensive = {"def": "spd", "spd": "def"}[config.DEFENSIVE_STAT]
    check_other_sp(config.DEFENDER_OTHER_SP, {"atk", "spa", "spe", other_defensive})
    existing_total = (
        config.EXISTING_HP_SP
        + config.EXISTING_DEF_SP
        + sum(config.DEFENDER_OTHER_SP.values())
    )
    assert existing_total <= TOTAL_CAP, (
        f"config.EXISTING_HP_SP + EXISTING_DEF_SP + DEFENDER_OTHER_SP = {existing_total} "
        "exceeds the 66-total-SP cap"
    )

    attacker = {
        "name": config.ATTACKER_NAME,
        "nature": config.ATTACKER_NATURE,
        "item": config.ATTACKER_ITEM,
        "ability": config.ATTACKER_ABILITY,
        "abilityOn": config.ATTACKER_ABILITY_ON,
        "boostedStat": config.ATTACKER_BOOSTED_STAT,
        "status": config.ATTACKER_STATUS,
        "sp": config.ATTACKER_SP,
        "boosts": {config.ATTACKING_STAT: clamp_boost(config.ATTACKER_BOOST)},
    }

    move = {
        "name": config.MOVE_NAME,
        "isCrit": config.MOVE_IS_CRIT,
    }

    return {
        "attacker": attacker,
        "defender_name": config.DEFENDER_NAME,
        "defender_ability": config.DEFENDER_ABILITY,
        "defender_ability_on": config.DEFENDER_ABILITY_ON,
        "defender_boosted_stat": config.DEFENDER_BOOSTED_STAT,
        "defender_item": config.DEFENDER_ITEM,
        "defender_nature": config.DEFENDER_NATURE,
        "defensive_stat": config.DEFENSIVE_STAT,
        "defender_boost": clamp_boost(config.DEFENDER_BOOST),
        "defender_status": config.DEFENDER_STATUS,
        "existing_hp": config.EXISTING_HP_SP,
        "existing_def": config.EXISTING_DEF_SP,
        "fixed_sp": config.DEFENDER_OTHER_SP,
        "budget": config.BUDGET,
        "move": move,
        "field": build_field(config),
        "tuner": config.TUNER,
        "survive_rolls": config.SURVIVE_ROLLS,
        "hits": config.HITS,
        "prior_damage_pct": config.PRIOR_DAMAGE_PCT,
    }


if __name__ == "__main__":
    parsed = parse_config()
    for nature, label, primary in resolve_defender_natures(
        parsed["defender_nature"], parsed["defensive_stat"]
    ):
        if label:
            print(f"\nDefender nature: {nature}  ({label})")
        optimise(parsed, nature, primary=primary)
