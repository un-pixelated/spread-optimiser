# core/shared.py — engine shared by calc/single and calc/multi:
# bridge process, damage/HP helpers, and nature/status validation constants.
# Nothing here is mode-specific — no config parsing, no nature auto-pick
# heuristics (single and multi each have their own, with different logic).

import json
import math
import os
import re
import subprocess
from fractions import Fraction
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


def _request(request, what) -> dict:
    _node.stdin.write(json.dumps(request) + "\n")
    _node.stdin.flush()
    line = _node.stdout.readline()
    if not line:
        raise RuntimeError("damage-calc bridge (bridge.js) exited unexpectedly")
    result = json.loads(line)
    if "error" in result:
        raise RuntimeError(f"{what} failed: {result['error']}")
    return result


def calc_damage(attacker, defender, move, field) -> dict:
    return _request(
        {"attacker": attacker, "defender": defender, "move": move, "field": field},
        f"damage calc for {attacker['name']} {move['name']} -> {defender['name']}",
    )


def calc_speed(pokemon, field) -> int:
    """`pokemon`'s final Speed on `field` (item, ability and weather applied)."""
    request = {"kind": "speed", "pokemon": pokemon, "field": field}
    return _request(request, f"speed calc for {pokemon['name']}")["speed"]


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


def survival_odds(turns, hp, max_hp=None, sitrus=False, eot=0, toxic=False):
    """(surviving, total): of every equally likely combination of rolls, how
    many leave the defender standing after the last hit. Exact integer counts,
    so a multi-hit check never depends on float rounding.

    `turns` is a list of turns, each a list of independent hits (each a list of
    equally likely rolls); the defender starts at `hp`. A Sitrus Berry
    (`sitrus`) heals max_hp // 4 once, as soon as HP drops to half or below --
    between hits of one turn too. Between turns (not after the last), HP
    changes by `eot` (end-of-turn healing minus chip, from the bridge) and, if
    `toxic`, by -(n * max_hp // 16) on the n-th turn end.
    """
    states = {(hp, False): 1}  # (HP left, berry eaten) -> combinations

    def eat_berry(states):
        if not sitrus:
            return states
        out = {}
        for (left, eaten), count in states.items():
            if not eaten and 2 * left <= max_hp:
                left, eaten = min(max_hp, left + max_hp // 4), True
            out[(left, eaten)] = out.get((left, eaten), 0) + count
        return out

    total = 1
    for turn_no, turn in enumerate(turns, 1):
        for dist in turn:
            total *= len(dist)
            hit = {}
            for (left, eaten), count in states.items():
                for roll in dist:
                    if roll < left:
                        key = (left - roll, eaten)
                        hit[key] = hit.get(key, 0) + count
            states = eat_berry(hit)
        if turn_no < len(turns):
            change = eot - (turn_no * max_hp // 16 if toxic else 0)
            after = {}
            for (left, eaten), count in states.items():
                left = min(max_hp, left + change)
                if left > 0:
                    after[(left, eaten)] = after.get((left, eaten), 0) + count
            states = eat_berry(after)
    return sum(states.values()), total


def turn_odds(parsed, turn, max_hp, chip, result):
    """Survival odds against `turn` (one turn's hit distributions) landing
    parsed["hits"] times, with the defender's Sitrus Berry and the end-of-turn
    effects in `result` (a bridge response) applied in between. Returns
    (odds, effects) -- `effects` names what actually came into play, for
    survival_lines()."""
    hits = parsed["hits"]
    sitrus = parsed["defender_item"] == "Sitrus Berry"
    effects = ["Sitrus Berry"] if sitrus and (hits > 1 or len(turn) > 1) else []
    if hits > 1:
        effects += result["eotEffects"]
    odds = survival_odds(
        [turn] * hits, max_hp - chip, max_hp, sitrus, result["eot"], result["toxic"]
    )
    return odds, effects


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
    < 16, HITS > 1, or a Sitrus Berry / end-of-turn effect was applied --
    otherwise survival is all-or-nothing on the summed max roll)."""
    lines = []
    if row["chip"]:
        lines.append(
            f"  Prior:     {row['chip']} HP already lost, "
            f"{row['HP'] - row['chip']} HP left before the hit"
        )
    if survive_rolls < 16 or row["hits"] > 1 or row["effects"]:
        surviving, total = row["odds"]
        hits = f"{row['hits']} hits on " if row["hits"] > 1 else ""
        effects = f"  (with {', '.join(row['effects'])})" if row["effects"] else ""
        lines.append(
            f"  Survives:  {hits}{surviving / total * 100:.1f}% of damage rolls{effects}"
        )
    return lines


def frontier_key(objective):
    """Ranks the spreads at one total SP for the frontier: most likely to
    survive first (so its survival milestones match survive.py exactly), then
    lowest `objective(row)` damage -- once survival is certain that is just the
    lowest-damage spread, same as OPTIMAL."""
    return lambda row: (-Fraction(*row["odds"]), objective(row))


def report_frontier(points, label, pct, survive_rolls):
    """Print the SP frontier and write all of it to the sweep log.

    `points` is [(total, row)], ascending: the best spread at each total SP
    added, ranked by frontier_key(). `label(row)` gives the spread ("4 HP / 12 DEF"), `pct(row)`
    the damage fraction the search minimises. The console shows only the rows
    worth reading -- every 8 SP for the overall shape, plus the totals where
    survival first becomes possible, first meets SURVIVE_ROLLS, and first
    becomes certain -- then one line on what the SP past that point buys.
    """

    def line(total, row, note=""):
        surviving, total_combos = row["odds"]
        return (
            f"+{total:<3} {label(row):<24} {pct(row) * 100:5.1f}%"
            f"   survives {surviving / total_combos * 100:5.1f}%{note}"
        )

    OUTPUTS_FILE.write_text("".join(line(t, r) + "\n" for t, r in points))

    def first(test):
        return next((t for t, r in points if test(r)), None)

    meets = first(lambda r: meets_survival(r["odds"], survive_rolls))
    milestones = [(first(lambda r: r["odds"][0] > 0), "can survive")]
    if survive_rolls < 16:
        milestones += [
            (meets, f"survives {survive_rolls}/16 rolls"),
            (first(lambda r: r["odds"][0] == r["odds"][1]), "always survives"),
        ]
    else:  # meeting 16/16 *is* always surviving
        milestones.append((meets, "always survives"))
    notes = {}
    for total, note in milestones:
        if total is not None:
            notes.setdefault(total, []).append(note)
    last = points[-1][0]

    hits = points[0][1]["hits"]
    print()
    print(
        "FRONTIER  (best spread at each total SP added"
        + (f"; survival over {hits} hits)" if hits > 1 else ")")
    )
    for total, row in points:
        if total % 8 == 0 or total == last or total in notes:
            note = f"   <- {', '.join(notes[total])}" if total in notes else ""
            print("  " + line(total, row, note))

    by_total = dict(points)
    print()
    if meets is None:
        print(f"Nothing up to +{last} SP survives.")
    elif meets < last:
        per_sp = (pct(by_total[meets]) - pct(by_total[last])) * 100 / (last - meets)
        print(
            f"Survives from +{meets} SP; past that, each extra SP lowers "
            f"damage by {per_sp:.2f}% on average."
        )
    else:
        print(f"Survives only at +{last} SP.")


def check_prior_damage(value):
    assert (
        isinstance(value, (int, float)) and 0 <= value < 100
    ), f"config.PRIOR_DAMAGE_PCT {value!r} must be a number from 0 up to (not including) 100"


def check_hits(value):
    assert (
        isinstance(value, int) and 1 <= value <= 10
    ), f"config.HITS {value!r} must be an integer from 1 to 10"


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
        for stat, d in zip(stats_used, stat_deltas, strict=True):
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

# (raised, lowered) stat of every non-neutral nature; the other five
# (Bashful, Docile, Hardy, Quirky, Serious) change nothing.
NATURE_EFFECTS = {
    "Lonely": ("atk", "def"),
    "Brave": ("atk", "spe"),
    "Adamant": ("atk", "spa"),
    "Naughty": ("atk", "spd"),
    "Bold": ("def", "atk"),
    "Relaxed": ("def", "spe"),
    "Impish": ("def", "spa"),
    "Lax": ("def", "spd"),
    "Timid": ("spe", "atk"),
    "Hasty": ("spe", "def"),
    "Jolly": ("spe", "spa"),
    "Naive": ("spe", "spd"),
    "Modest": ("spa", "atk"),
    "Mild": ("spa", "def"),
    "Quiet": ("spa", "spe"),
    "Rash": ("spa", "spd"),
    "Calm": ("spd", "atk"),
    "Gentle": ("spd", "def"),
    "Sassy": ("spd", "spe"),
    "Careful": ("spd", "spa"),
}


def nature_modifier(nature, stat) -> int:
    """+1 if `nature` raises `stat`, -1 if it lowers it, else 0."""
    raised, lowered = NATURE_EFFECTS.get(nature, (None, None))
    return (stat == raised) - (stat == lowered)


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
