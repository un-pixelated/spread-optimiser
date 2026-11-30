# Multi-attack defensive optimiser for Pokémon Champions
# Minimises the damage from 2-4 attackers against one shared defender: their
# summed damage (COMBINE = "sum"), or the worst single hit (COMBINE = "each").
# Uses @smogon/calc via bridge.js for damage calculation. Console output plus
# a full sweep log at outputs/outputs.txt.

import sys
from fractions import Fraction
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

# Printed when no spread fits the SP caps under the configured budget.
NO_SPREAD_MSG = (
    "\nNo valid spread found — check your existing SPs / budget don't "
    "push any stat past 32, or (with attackers hitting both DEF and "
    "SPD) the combined HP+DEF+SPD total past 66."
)

# Only these three natures are ever worth trying: the defender never attacks
# in this calculator, so a nature's "cost" only matters when it falls on the
# other defensive stat (Lax/Gentle) — it's always invisible when it falls on
# Atk/SpA/Speed (Bold/Calm). Lax/Gentle can only ever tie Bold/Calm (when the
# stat they trade away isn't being attacked) or lose to them — never win.
NATURE_CANDIDATES = ["Bold", "Calm", "Serious"]


def parse_config_multi() -> dict:
    assert (
        2 <= len(config.ATTACKERS) <= 4
    ), f"config.ATTACKERS must have 2 to 4 entries, got {len(config.ATTACKERS)}"

    # A pasted set overrides the matching fields before anything is validated:
    # per attacker via its "set" key, and DEFENDER_SET for the defender, whose
    # HP/DEF/SPD SP are what's being optimised -- only its Atk/SpA/Spe are kept
    # (as DEFENDER_OTHER_SP).
    for a in config.ATTACKERS:
        if a["set"]:
            a.update(set_overrides(a["set"]))
    if config.DEFENDER_SET:
        for field, value in set_overrides(
            config.DEFENDER_SET, ("hp", "def", "spd")
        ).items():
            target = (
                "DEFENDER_OTHER_SP" if field == "sp" else f"DEFENDER_{field.upper()}"
            )
            setattr(config, target, value)

    for i, a in enumerate(config.ATTACKERS):
        # "def" covers Body Press, which hits off the attacker's own Defense
        # (so a boost like Iron Defense must land on "def").
        assert a["attacking_stat"] in (
            "atk",
            "spa",
            "def",
            "spd",
        ), f"config.ATTACKERS[{i}]['attacking_stat'] must be 'atk', 'spa', 'def', or 'spd'"
        assert a["defensive_stat"] in (
            "def",
            "spd",
        ), f"config.ATTACKERS[{i}]['defensive_stat'] must be 'def' or 'spd'"
        assert (
            a["nature"] in VALID_NATURES
        ), f"config.ATTACKERS[{i}]['nature'] {a['nature']!r} is not a real nature"
        check_status(a["status"], f"config.ATTACKERS[{i}]['status']")
        check_boosted_stat(
            a["boosted_stat"], a["ability"], f"config.ATTACKERS[{i}]['boosted_stat']"
        )

    assert config.DEFENDER_NATURE is None or config.DEFENDER_NATURE in VALID_NATURES, (
        f"config.DEFENDER_NATURE {config.DEFENDER_NATURE!r} is not a real nature "
        "(use the Python value None to auto-pick the best of Bold/Calm/Serious)"
    )
    check_status(config.DEFENDER_STATUS, "config.DEFENDER_STATUS")
    check_boosted_stat(
        config.DEFENDER_BOOSTED_STAT,
        config.DEFENDER_ABILITY,
        "config.DEFENDER_BOOSTED_STAT",
    )
    check_survive_rolls(config.SURVIVE_ROLLS)
    check_hits(config.HITS)
    check_prior_damage(config.PRIOR_DAMAGE_PCT)
    assert config.COMBINE in (
        "sum",
        "each",
    ), f"config.COMBINE {config.COMBINE!r} must be 'sum' or 'each'"

    if config.TUNER is not None:
        # Priority must be a stat the search actually tracks: "hp" always,
        # "def"/"spd" only if some attacker's move hits it.
        tracked = ["hp"] + sorted({a["defensive_stat"] for a in config.ATTACKERS})
        assert config.TUNER["priority"] in tracked, (
            f"config.TUNER['priority'] {config.TUNER['priority']!r} must be one of "
            f"{tracked} (only stats your attackers' moves actually hit, plus 'hp')"
        )

    # Champions caps SP two ways: 32 per stat, 66 total across all stats on
    # one Pokemon.
    check_sp_cap(config.EXISTING_HP_SP, "config.EXISTING_HP_SP")
    check_sp_cap(config.EXISTING_DEF_SP, "config.EXISTING_DEF_SP")
    check_sp_cap(config.EXISTING_SPD_SP, "config.EXISTING_SPD_SP")
    check_other_sp(config.DEFENDER_OTHER_SP, {"atk", "spa", "spe"})
    existing_total = (
        config.EXISTING_HP_SP
        + config.EXISTING_DEF_SP
        + config.EXISTING_SPD_SP
        + sum(config.DEFENDER_OTHER_SP.values())
    )
    assert existing_total <= TOTAL_CAP, (
        f"config.EXISTING_HP_SP + EXISTING_DEF_SP + EXISTING_SPD_SP + DEFENDER_OTHER_SP "
        f"= {existing_total} exceeds the 66-total-SP cap"
    )
    # SP the sweep holds fixed: DEFENDER_OTHER_SP plus the existing SP of
    # whichever defensive stat no attacker hits (still part of the Pokemon --
    # it counts toward the 66 total and is sent to the calc).
    hit = {a["defensive_stat"] for a in config.ATTACKERS}
    existing_defensive = {"def": config.EXISTING_DEF_SP, "spd": config.EXISTING_SPD_SP}
    fixed_sp = {
        **config.DEFENDER_OTHER_SP,
        **{s: v for s, v in existing_defensive.items() if s not in hit},
    }

    attackers = []
    for a in config.ATTACKERS:
        attackers.append(
            {
                "attacker": {
                    "name": a["name"],
                    "nature": a["nature"],
                    "item": a["item"],
                    "ability": a["ability"],
                    "abilityOn": a["ability_on"],
                    "boostedStat": a["boosted_stat"],
                    "status": a["status"],
                    "sp": a["sp"],
                    "boosts": {a["attacking_stat"]: clamp_boost(a["boost"])},
                },
                "move": {
                    "name": a["move_name"],
                    "isCrit": a["move_is_crit"],
                },
                "defensive_stat": a["defensive_stat"],
                "defender_boost": clamp_boost(a["defender_boost"]),
            }
        )

    return {
        "attackers": attackers,
        "defender_name": config.DEFENDER_NAME,
        "defender_nature": config.DEFENDER_NATURE,
        "defender_item": config.DEFENDER_ITEM,
        "defender_ability": config.DEFENDER_ABILITY,
        "defender_ability_on": config.DEFENDER_ABILITY_ON,
        "defender_boosted_stat": config.DEFENDER_BOOSTED_STAT,
        "defender_status": config.DEFENDER_STATUS,
        "existing_hp": config.EXISTING_HP_SP,
        "existing_def": config.EXISTING_DEF_SP,
        "existing_spd": config.EXISTING_SPD_SP,
        "fixed_sp": fixed_sp,
        "budget": config.BUDGET,
        "field": build_field(config),
        "tuner": config.TUNER,
        "combine": config.COMBINE,
        "survive_rolls": config.SURVIVE_ROLLS,
        "hits": config.HITS,
        "prior_damage_pct": config.PRIOR_DAMAGE_PCT,
    }


def tracked(parsed):
    """(stats_used, existing): HP plus only the defensive stats some attacker
    actually hits -- 1 or 2 of DEF/SPD no matter how many attackers."""
    stats_used = sorted({a["defensive_stat"] for a in parsed["attackers"]})
    all_existing = {"def": parsed["existing_def"], "spd": parsed["existing_spd"]}
    existing = {"hp": parsed["existing_hp"], **{s: all_existing[s] for s in stats_used}}
    return stats_used, existing


def evaluate(parsed, nature, spread, deltas) -> dict:
    """Every attacker's max-roll damage against one spread.

    Returns a sweep row keyed HP_SP + delta_hp, plus <stat>_SP + delta_<stat>
    for each tracked stat. HP is computed once from the first result's base HP
    and the spread's HP SP. `odds` is the survival odds against the combined
    rolls (COMBINE = "sum") or against the hardest-hitting attacker on its own
    ("each") -- surviving each hit separately means surviving the worst one.
    In sum mode the attackers hit in config order, which matters for when a
    Sitrus Berry triggers.
    Shared by optimise_multi() and survive.py's find_min_sp_multi().
    """
    row = {"HP_SP": spread["hp"], "delta_hp": deltas["hp"]}
    for stat in spread:
        if stat != "hp":
            row[f"{stat}_SP"] = spread[stat]
            row[f"delta_{stat}"] = deltas[stat]

    HP = None
    total_dmg = 0
    per_attacker = []
    rolls = []
    for a in parsed["attackers"]:
        defender = build_defender(
            parsed, nature, spread, a["defensive_stat"], a["defender_boost"]
        )
        result = calc_damage(a["attacker"], defender, a["move"], parsed["field"])
        if HP is None:
            HP = calc_hp(result["defenderBaseHp"], spread["hp"])
            first = result  # end-of-turn effects are the defender's own
        dmg = result["max"]
        total_dmg += dmg
        rolls.extend(result["rolls"])
        per_attacker.append(
            {
                "name": a["attacker"]["name"],
                "move": a["move"]["name"],
                "dmg": dmg,
                "desc": result["desc"],
                "rolls": result["rolls"],
            }
        )

    row["HP"] = HP
    row["per_attacker"] = per_attacker
    row["total_dmg"] = total_dmg
    row["total_pct"] = total_dmg / HP
    row["worst_pct"] = max(pa["dmg"] for pa in per_attacker) / HP
    row["chip"] = prior_damage(HP, parsed["prior_damage_pct"])
    row["hits"] = parsed["hits"]
    if parsed["combine"] == "each":
        row["odds"], row["effects"] = min(
            (
                turn_odds(parsed, pa["rolls"], HP, row["chip"], first)
                for pa in per_attacker
            ),
            key=lambda odds_effects: Fraction(*odds_effects[0]),
        )
    else:
        row["odds"], row["effects"] = turn_odds(parsed, rolls, HP, row["chip"], first)
    return row


def objective(row, parsed) -> float:
    """What the search minimises: summed damage % (COMBINE = "sum") or the
    worst single attacker's damage % ("each")."""
    return row["worst_pct"] if parsed["combine"] == "each" else row["total_pct"]


def damage_line(row, parsed, suffix="") -> str:
    """The summary damage line: `Combined:` in sum mode, `Worst:` (the
    hardest-hitting attacker) in each mode."""
    if parsed["combine"] == "each":
        worst = max(row["per_attacker"], key=lambda pa: pa["dmg"])
        label, dmg = f"Worst:     {worst['move']}, ", worst["dmg"]
    else:
        label, dmg = "Combined:  ", row["total_dmg"]
    pct = objective(row, parsed) * 100
    return (
        f"  {label}{dmg} / {row['HP']} HP"
        f"  ({pct:.1f}% dealt, {100 - pct - chip_pct(row):.1f}% remaining{suffix})"
    )


def optimise_multi(parsed: dict, nature: str) -> dict | None:
    stats_used, existing = tracked(parsed)
    # With one tracked stat the 2 x 32 = 64 ceiling already sits under the
    # 66-total cap; with two, 66 is the binding ceiling (3 x 32 = 96 would
    # overshoot it). iter_spreads owns the 32-per-stat and 66-total
    # enforcement either way.
    hard_cap = 64 if len(stats_used) == 1 else 66
    fixed = sum(parsed["fixed_sp"].values())
    cap = budget_cap(sum(existing.values()), parsed["budget"], hard_cap, fixed)

    sweep = [
        evaluate(parsed, nature, spread, deltas)
        for spread, deltas in iter_spreads(existing, stats_used, cap, fixed)
    ]
    if not sweep:
        return None

    # min() keeps the first of equal minima, same as a strict `<` scan
    best = min(sweep, key=lambda r: objective(r, parsed))
    return {"stats_used": stats_used, "sweep": sweep, "best": best}


def _spread_label(stats_used, row, prefix="") -> str:
    if len(stats_used) == 1:
        stat = stats_used[0]
        return (
            f"{prefix}{row['HP_SP']} HP / {row[f'{stat}_SP']} {stat.upper()}"
            f"  ({prefix}+{row['delta_hp']} HP / +{row[f'delta_{stat}']} {stat.upper()})"
        )
    return (
        f"{prefix}{row['HP_SP']} HP / {row['def_SP']} DEF / {row['spd_SP']} SPD"
        f"  (+{row['delta_hp']} HP / +{row['delta_def']} DEF / +{row['delta_spd']} SPD)"
    )


def sweep_log_line(stats_used, row, parsed) -> str:
    """One outputs.txt sweep line for `row` (a calc row or a survive point):
    HP/stat deltas, running totals, each move's %, and the summed % (or the
    worst move's %, in each mode)."""
    if len(stats_used) == 1:
        stat = stats_used[0]
        head = f"+{row['delta_hp']:>2} HP / +{row[f'delta_{stat}']:>2} {stat.upper()}"
        totals = f"{row['HP_SP']}/{row[f'{stat}_SP']}"
    else:
        head = (
            f"+{row['delta_hp']:>2} HP / +{row['delta_def']:>2} DEF"
            f" / +{row['delta_spd']:>2} SPD"
        )
        totals = f"{row['HP_SP']}/{row['def_SP']}/{row['spd_SP']}"

    move_pcts = "  ".join(
        f"move{i}={pa['dmg'] / row['HP'] * 100:.1f}%"
        for i, pa in enumerate(row["per_attacker"], 1)
    )
    if parsed["combine"] == "each":
        return f"{head}  (totals {totals})  {move_pcts}  worst={row['worst_pct'] * 100:.2f}%"
    sum_pct = row["total_dmg"] / row["HP"] * 100
    return f"{head}  (totals {totals})  {move_pcts}  sum={sum_pct:.2f}%"


def print_attacker_lines(best):
    for i, pa in enumerate(best["per_attacker"], 1):
        pct = pa["dmg"] / best["HP"] * 100
        print(
            f"  Move {i} ({pa['name']} — {pa['move']}):  {pa['dmg']} / {best['HP']} HP  ({pct:.1f}%)"
        )
        print(f"    {pa['desc']}")


# ── tuner ────────────────────────────────────────────────
# Among all spreads whose damage % (combined, or worst hit in each mode) is
# within `tolerance` pp of the optimum, pick the one that maximises the
# prioritised stat's SP. Ties broken by maximising the remaining tracked
# stats. If `tolerance` is omitted, skip the near-optimal filter entirely and
# instead maximise the prioritised stat's SP among only the spreads that
# survive.


def tune_multi(
    sweep: list[dict],  # optimise_multi()'s sweep rows
    stats_used: list[str],
    priority: str,  # 'hp', 'def', or 'spd' (must be tracked)
    tolerance: float | None,  # percentage points, e.g. 0.5 means ±0.5%; or None
    parsed: dict,
) -> dict | None:
    if not sweep:
        return None

    if tolerance is None:
        survive_rolls = parsed["survive_rolls"]
        candidates = [r for r in sweep if meets_survival(r["odds"], survive_rolls)]
    else:
        best_pct = min(objective(r, parsed) for r in sweep) * 100
        threshold = best_pct + tolerance  # we accept up to this % damage
        candidates = [r for r in sweep if objective(r, parsed) * 100 <= threshold]

    if not candidates:
        return None

    order = [priority] + [s for s in ["hp", *stats_used] if s != priority]
    return max(
        candidates,
        key=lambda r: tuple(r["HP_SP" if s == "hp" else f"{s}_SP"] for s in order),
    )


def print_tuned_multi(result: dict, parsed: dict):
    stats_used = result["stats_used"]
    best = result["best"]
    tuner = parsed["tuner"]
    survive_rolls = parsed["survive_rolls"]
    priority = tuner["priority"]  # 'hp', 'def', or 'spd'
    tolerance = tuner.get("tolerance")  # percentage points, optional

    tuned = tune_multi(result["sweep"], stats_used, priority, tolerance, parsed)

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
    elif tuned is best:
        print("  No different spread found — same as optimal.")
    else:
        t_pct = objective(tuned, parsed) * 100
        opt_pct = objective(best, parsed) * 100
        sacrifice = t_pct - opt_pct

        print(f"  Spread:  {_spread_label(stats_used, tuned)}")
        print_attacker_lines(tuned)
        print(damage_line(tuned, parsed, f", +{sacrifice:.2f}% vs optimal"))
        for line in survival_lines(tuned, survive_rolls):
            print(line)


def select_nature(natures, metric):
    """Lowest metric(nature) wins; ties break toward NATURE_CANDIDATES order."""
    return min(natures, key=lambda n: (metric(n), NATURE_CANDIDATES.index(n)))


def report_multi(result: dict, parsed: dict, primary: bool):
    stats_used = result["stats_used"]
    best = result["best"]

    if primary:
        OUTPUTS_FILE.write_text(
            "".join(
                sweep_log_line(stats_used, row, parsed) + "\n"
                for row in result["sweep"]
            )
        )

    print()
    print("OPTIMAL")
    print(f"  Spread:  {_spread_label(stats_used, best)}")
    print_attacker_lines(best)
    print(damage_line(best, parsed))
    for line in survival_lines(best, parsed["survive_rolls"]):
        print(line)

    if parsed["tuner"]:
        print_tuned_multi(result, parsed)

    if primary:
        print()
        print(f"Sweep log: {OUTPUTS_FILE.relative_to(ROOT_DIR)}")


if __name__ == "__main__":
    parsed = parse_config_multi()

    if parsed["defender_nature"] is not None:
        nature = parsed["defender_nature"]
        print(f"\nDefender nature: {nature}")
        result = optimise_multi(parsed, nature)
        if result is None:
            print(NO_SPREAD_MSG)
        else:
            report_multi(result, parsed, primary=True)
    else:
        candidates = {n: optimise_multi(parsed, n) for n in NATURE_CANDIDATES}
        valid = {nature: r for nature, r in candidates.items() if r is not None}

        if not valid:
            print(NO_SPREAD_MSG)
        else:
            winner = select_nature(valid, lambda n: objective(valid[n]["best"], parsed))
            lowest = "worst-hit" if parsed["combine"] == "each" else "total"
            print(
                f"\nDefender nature: {winner}  (auto-selected, lowest {lowest} damage among Bold/Calm/Serious)"
            )
            report_multi(valid[winner], parsed, primary=True)

            if winner != "Serious" and "Serious" in valid:
                print("\nDefender nature: Serious  (neutral fallback, for comparison)")
                report_multi(valid["Serious"], parsed, primary=False)
