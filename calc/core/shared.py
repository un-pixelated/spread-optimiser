# core/shared.py — engine shared by calc/single and calc/multi:
# bridge process, damage/HP helpers, and nature/status validation constants.
# Nothing here is mode-specific — no config parsing, no nature auto-pick
# heuristics (single and multi each have their own, with different logic).

import math
import os
import re
import subprocess
import json
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
BRIDGE = str(ROOT_DIR / "bridge.js")

# Shared output-log location (single/ and multi/ all write the same file).
# SPREAD_OPTIMISER_OUTPUTS (relative to the repo root) redirects it -- the
# test suite uses this so it never clobbers your own outputs/outputs.txt.
OUTPUTS_DIR = ROOT_DIR / os.environ.get("SPREAD_OPTIMISER_OUTPUTS", "outputs")
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_FILE = OUTPUTS_DIR / "outputs.txt"

# Champions' two SP caps, in ONE place: 32 per stat, 66 total across all stats
# on the Pokemon. Every spread the optimiser considers is enumerated through
# iter_spreads() below, so these are the only definitions of the caps in the
# codebase -- there is no per-file copy to drift out of sync.
PER_STAT_CAP = 32
TOTAL_CAP = 66

# One persistent Node process per Python process that imports this module.
_node = subprocess.Popen(
    ["node", BRIDGE],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)


def calc_damage(attacker, defender, move, field) -> dict:
    payload = (
        json.dumps(
            {
                "attacker": attacker,
                "defender": defender,
                "move": move,
                "field": field,
            }
        )
        + "\n"
    )
    _node.stdin.write(payload)
    _node.stdin.flush()
    line = _node.stdout.readline()
    if not line:
        raise RuntimeError("damage-calc bridge (bridge.js) exited unexpectedly")
    result = json.loads(line)
    if "error" in result:
        raise RuntimeError(
            f"damage calc failed for {attacker['name']} {move['name']} -> "
            f"{defender['name']}: {result['error']}"
        )
    return result


def calc_hp(base: int, sp: int) -> int:
    return base + sp + 75


def clamp_boost(n: int) -> int:
    return max(-6, min(6, n))


def build_defender(parsed, nature, sp, boost_stat, boost) -> dict:
    """The @smogon/calc defender payload, built the same way everywhere.

    `parsed` is either mode's parsed config (both use the same defender_*
    keys); `sp` is the spread being tried, merged over the SP held fixed in
    untracked stats. The single stage boost lands on `boost_stat` (the stat
    the move hits).
    """
    return {
        "name": parsed["defender_name"],
        "nature": nature,
        "item": parsed["defender_item"],
        "ability": parsed["defender_ability"],
        "abilityOn": parsed["defender_ability_on"],
        "boostedStat": parsed["defender_boosted_stat"],
        "status": parsed["defender_status"],
        "sp": {**parsed["fixed_sp"], **sp},
        "boosts": {boost_stat: boost},
    }


def survival_odds(distributions, hp) -> tuple[int, int]:
    """(surviving, total): of every equally likely combination of rolls across
    `distributions` (independent hits, each a list of equally likely rolls),
    how many sum to less than `hp`. Exact integer counts, so a multi-attacker
    check never depends on float rounding."""
    sums = {0: 1}
    for dist in distributions:
        combined = {}
        for subtotal, count in sums.items():
            for roll in dist:
                combined[subtotal + roll] = combined.get(subtotal + roll, 0) + count
        sums = combined
    surviving = sum(count for subtotal, count in sums.items() if subtotal < hp)
    return surviving, sum(sums.values())


def meets_survival(odds, survive_rolls) -> bool:
    """True if `odds` survives at least `survive_rolls` out of 16. At 16 this
    is exactly "the max roll (summed across attackers) is below HP"."""
    surviving, total = odds
    return surviving * 16 >= survive_rolls * total


def prior_damage(hp, pct) -> int:
    """HP already lost before the hit (PRIOR_DAMAGE_PCT of max HP, rounded
    down like hazard/recoil damage -- 12.5% is Stealth Rock's floor(HP/8))."""
    return math.floor(hp * pct / 100)


def chip_pct(row) -> float:
    """Prior damage as a % of max HP, subtracted from every "% remaining"."""
    return row["chip"] / row["HP"] * 100


def survival_lines(row, survive_rolls) -> list[str]:
    """Console lines qualifying a spread's survival: prior chip damage (when
    PRIOR_DAMAGE_PCT > 0) and its exact survival chance (when SURVIVE_ROLLS
    < 16 -- at 16 survival is all-or-nothing on the max roll)."""
    lines = []
    if row["chip"]:
        lines.append(
            f"  Prior:     {row['chip']} HP already lost, "
            f"{row['HP'] - row['chip']} HP left before the hit"
        )
    if survive_rolls < 16:
        surviving, total = row["odds"]
        lines.append(f"  Survives:  {surviving / total * 100:.1f}% of damage rolls")
    return lines


def check_prior_damage(value):
    assert (
        isinstance(value, (int, float)) and 0 <= value < 100
    ), f"config.PRIOR_DAMAGE_PCT {value!r} must be a number from 0 up to (not including) 100"


def check_survive_rolls(value):
    assert (
        isinstance(value, int) and 1 <= value <= 16
    ), f"config.SURVIVE_ROLLS {value!r} must be an integer from 1 to 16"


def budget_cap(existing_total: int, budget: int, hard_cap: int, fixed: int = 0) -> int:
    """SP a sweep may actually spend, given SPs already invested.

    Caps `budget` so `existing_total + spent` never exceeds `hard_cap` -- this
    is the "user forgot to reduce the budget after adding existing stats, so
    just use all the bulk that fits" behaviour. `hard_cap` is 64 (2 x 32) for a
    2-stat sweep, 66 (the total-SP cap) for a 3-stat one. `fixed` is SP sitting
    in stats the sweep doesn't track (e.g. Atk/Spe), which still count toward
    the 66 total.
    """
    return min(budget, hard_cap - existing_total, TOTAL_CAP - existing_total - fixed)


def _stat_delta_tuples(total, n):
    """Yield every n-tuple of non-negative ints summing to <= `total`, in
    odometer order (first index outermost, each ascending). The leftover
    `total - sum(tuple)` is the HP delta, assigned by iter_spreads().

    For n == 1 this is (0,), (1,), ..., (total,); for n == 2 it is the
    delta_def-outer / delta_spd-inner nesting the search loops have always
    used -- reproducing it exactly keeps the sweep logs byte-identical.
    """
    if n == 0:
        yield ()
        return
    for first in range(total + 1):
        for rest in _stat_delta_tuples(total - first, n - 1):
            yield (first,) + rest


def iter_spreads(existing, stats_used, total, fixed=0):
    """Yield every valid (spread, deltas) whose deltas sum to exactly `total`.

    `existing` maps each tracked stat ("hp" plus each stat in `stats_used`) to
    its already-invested SP; `stats_used` is a sorted subset of ("def", "spd").
    Both dicts yielded are keyed the same way (absolute SPs in `spread`, the
    added SPs in `deltas`). Spreads breaking the 32-per-stat or 66-total cap are
    skipped, so this is the single chokepoint where those caps are enforced.

    `fixed` is the SP total in untracked stats (DEFENDER_OTHER_SP, plus multi's
    untracked EXISTING_DEF/SPD_SP); it counts toward the 66 cap alongside the
    tracked stats.
    """
    for stat_deltas in _stat_delta_tuples(total, len(stats_used)):
        delta_hp = total - sum(stat_deltas)
        deltas = {"hp": delta_hp}
        spread = {"hp": existing["hp"] + delta_hp}
        for stat, d in zip(stats_used, stat_deltas):
            deltas[stat] = d
            spread[stat] = existing[stat] + d
        if any(v > PER_STAT_CAP for v in spread.values()):
            continue
        if sum(spread.values()) + fixed > TOTAL_CAP:
            continue
        yield spread, deltas


VALID_NATURES = {
    "Adamant",
    "Bashful",
    "Bold",
    "Brave",
    "Calm",
    "Careful",
    "Docile",
    "Gentle",
    "Hardy",
    "Hasty",
    "Impish",
    "Jolly",
    "Lax",
    "Lonely",
    "Mild",
    "Modest",
    "Naive",
    "Naughty",
    "Quiet",
    "Quirky",
    "Rash",
    "Relaxed",
    "Sassy",
    "Serious",
    "Timid",
}

VALID_STATUSES = {"slp", "psn", "brn", "frz", "par", "tox"}

VALID_TERRAINS = {None, "Electric", "Grassy", "Misty", "Psychic"}

# @smogon/calc's gen-9 weathers (Hail was replaced by Snow in gen 9).
VALID_WEATHERS = {
    None,
    "Sand",
    "Sun",
    "Rain",
    "Snow",
    "Harsh Sunshine",
    "Heavy Rain",
    "Strong Winds",
}

VALID_GAME_TYPES = {"Singles", "Doubles"}


def check_status(value, name):
    assert value is None or value in VALID_STATUSES, (
        f"{name} {value!r} is not a valid status "
        "(use one of 'slp', 'psn', 'brn', 'frz', 'par', 'tox', or None)"
    )


def check_sp_cap(value, name):
    # Checked upfront so a bad config value fails clearly instead of
    # iter_spreads() silently filtering out every point in the sweep.
    assert value <= PER_STAT_CAP, f"{name} {value!r} exceeds the 32-per-stat cap"


def check_boosted_stat(value, ability, name):
    """A forced Protosynthesis/Quark Drive stat. @smogon/calc applies a forced
    boostedStat whatever the ability, so only allow it where it's real."""
    assert value in (None, "atk", "def", "spa", "spd", "spe"), (
        f"{name} {value!r} must be None (auto) or one of "
        "'atk', 'def', 'spa', 'spd', 'spe'"
    )
    assert value is None or ability in ("Protosynthesis", "Quark Drive"), (
        f"{name} is set but the ability is {ability!r} -- only Protosynthesis "
        "and Quark Drive have a boosted stat"
    )


def check_other_sp(other_sp, allowed):
    """DEFENDER_OTHER_SP: SP in stats the sweep doesn't optimise."""
    for stat, value in other_sp.items():
        assert stat in allowed, (
            f"config.DEFENDER_OTHER_SP key {stat!r} must be one of {sorted(allowed)} "
            "(HP and the stats being optimised come from EXISTING_*_SP)"
        )
        check_sp_cap(value, f"config.DEFENDER_OTHER_SP[{stat!r}]")


SHOWDOWN_STATS = {
    "HP": "hp",
    "Atk": "atk",
    "Def": "def",
    "SpA": "spa",
    "SpD": "spd",
    "Spe": "spe",
}


def parse_showdown_set(text) -> dict:
    """Parse one Showdown-format set -- what PKHeX's "Export Showdown" and the
    Showdown teambuilder produce:

        Nickname (Species) (F) @ Item
        Ability: Some Ability
        SPs: 2 HP / 32 Atk / 32 Spe      (or "EVs: ...")
        Jolly Nature
        - Move ...

    Returns {"name", "item", "ability", "nature", "sp"}; fields the set leaves
    out are None (sp: {}). Moves, level, IVs, Tera Type etc. are ignored.

    Stat values on an "SPs:" line are SP. On an "EVs:" line they are read as
    SP if they fit Champions' caps (each <= 32, total <= 66) -- PKHeX exports
    Champions spreads that way -- and otherwise as mainline EVs, converted to
    the SP giving the same level-50 stat (EV // 8, so 252 -> 31).
    """
    lines = [line.strip() for line in text.strip().splitlines() if line.strip()]
    head, _, item = lines[0].partition(" @ ")
    head = re.sub(r"\s*\((M|F)\)$", "", head.strip())
    nicknamed = re.search(r"\(([^()]+)\)$", head)
    parsed = {
        "name": (nicknamed.group(1) if nicknamed else head).strip(),
        "item": item.strip() or None,
        "ability": None,
        "nature": None,
        "sp": {},
    }
    for line in lines[1:]:
        if line.startswith("Ability:"):
            parsed["ability"] = line.split(":", 1)[1].strip()
        elif line.endswith(" Nature"):
            parsed["nature"] = line[: -len(" Nature")].strip()
        elif line.startswith(("EVs:", "SPs:")):
            label, _, spread = line.partition(":")
            values = {}
            for part in spread.split("/"):
                amount, stat = part.split()
                assert stat in SHOWDOWN_STATS, f"unknown stat {stat!r} in set: {line!r}"
                values[SHOWDOWN_STATS[stat]] = int(amount)
            fits_sp = (
                all(v <= PER_STAT_CAP for v in values.values())
                and sum(values.values()) <= TOTAL_CAP
            )
            if label == "EVs" and not fits_sp:
                values = {stat: min(v // 8, PER_STAT_CAP) for stat, v in values.items()}
            parsed["sp"] = values
    return parsed


def set_overrides(text, skip_stats=()) -> dict:
    """{field: value} for every field a pasted set specifies (name, item,
    ability, nature, sp), with `skip_stats` dropped from its SP."""
    parsed = parse_showdown_set(text)
    overrides = {"name": parsed["name"]}
    for field in ("item", "ability", "nature"):
        if parsed[field] is not None:
            overrides[field] = parsed[field]
    if parsed["sp"]:
        overrides["sp"] = {
            stat: v for stat, v in parsed["sp"].items() if stat not in skip_stats
        }
    return overrides


def build_field(cfg) -> dict:
    """The field payload from a config module -- single/ and multi/ share
    the same field settings (weather/terrain/screens are global state)."""
    assert (
        cfg.TERRAIN in VALID_TERRAINS
    ), "config.TERRAIN must be one of None, 'Electric', 'Grassy', 'Misty', 'Psychic'"
    assert cfg.WEATHER in VALID_WEATHERS, (
        f"config.WEATHER {cfg.WEATHER!r} must be one of None, 'Sand', 'Sun', 'Rain', "
        "'Snow', 'Harsh Sunshine', 'Heavy Rain', 'Strong Winds'"
    )
    assert (
        cfg.GAME_TYPE in VALID_GAME_TYPES
    ), f"config.GAME_TYPE {cfg.GAME_TYPE!r} must be 'Singles' or 'Doubles'"
    return {
        "gameType": cfg.GAME_TYPE,
        "weather": cfg.WEATHER,
        "terrain": cfg.TERRAIN,
        "isReflect": cfg.IS_REFLECT,
        "isLightScreen": cfg.IS_LIGHT_SCREEN,
        "isAuroraVeil": cfg.IS_AURORA_VEIL,
        "isHelpingHand": cfg.IS_HELPING_HAND,
        "isFriendGuard": cfg.IS_FRIEND_GUARD,
    }
