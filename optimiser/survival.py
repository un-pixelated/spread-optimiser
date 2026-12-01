"""Exact survival odds over damage rolls, Sitrus Berry and end-of-turn effects."""

import math


def survival_odds(turns, hp, max_hp=None, sitrus=False, eot=(), toxic=False):
    """(surviving, total): of every equally likely combination of rolls, how
    many leave the defender standing after the last hit. Exact integer counts,
    so a multi-hit check never depends on float rounding.

    `turns` is a list of turns, each a list of independent hits (each a list of
    equally likely rolls); the defender starts at `hp`. A Sitrus Berry
    (`sitrus`) heals max_hp // 4 once, as soon as HP is half or below -- before
    the first hit if prior damage already got it there, and between hits of
    one turn too. Between turns (not after the last), each HP change in `eot`
    (the end-of-turn effects in game order, from the bridge) applies one at a
    time, then, if `toxic`, -(n * max(1, max_hp // 16)) on the n-th turn end
    (Showdown floors the 1/16 first): HP is capped at max_hp, can faint, and
    can trigger the berry after each one.
    """

    def eat_berry(states):
        if not sitrus:
            return states
        out = {}
        for (left, eaten), count in states.items():
            if not eaten and 2 * left <= max_hp:
                left, eaten = min(max_hp, left + max_hp // 4), True
            out[(left, eaten)] = out.get((left, eaten), 0) + count
        return out

    states = eat_berry({(hp, False): 1})  # (HP left, berry eaten) -> combinations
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
        if turn_no == len(turns):
            break
        changes = [*eot, -turn_no * max(1, max_hp // 16)] if toxic else eot
        for change in changes:
            after = {}
            for (left, eaten), count in states.items():
                left = min(max_hp, left + change)
                if left > 0:
                    after[(left, eaten)] = after.get((left, eaten), 0) + count
            states = eat_berry(after)
    return sum(states.values()), total


def turn_odds(turn, max_hp, chip, result, hits, sitrus):
    """(odds, effects) for `turn` (one turn's hit distributions) landing `hits`
    times on a defender at `max_hp - chip`, with its Sitrus Berry and the
    end-of-turn effects in `result` (a bridge response) in between. `effects`
    names what actually came into play."""
    eaten_early = 2 * (max_hp - chip) <= max_hp  # by the prior damage
    effects = []
    if sitrus and (hits > 1 or len(turn) > 1 or eaten_early):
        effects.append("Sitrus Berry")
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
    """HP already lost before the hit, rounded down like hazard and recoil
    damage (12.5% is Stealth Rock's floor(HP / 8))."""
    return math.floor(hp * pct / 100)
