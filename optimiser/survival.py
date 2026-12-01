"""Exact survival odds over damage rolls, the defender's berry and end-of-turn
effects (the rules themselves live in effects.py)."""

import math

from . import effects


def survival_odds(turns, hp, max_hp=None, berry=None, eot=()):
    """(surviving, total): of every equally likely outcome, how many leave the
    defender standing after the last hit. Exact integer counts, so a multi-hit
    check never depends on float rounding.

    `turns` is a list of turns, each a list of independent hits (each a list of
    equally likely rolls); the defender starts at `hp`. `berry` (an
    effects.Berry) is eaten as soon as HP is at or below its threshold --
    before the first hit if prior damage already got it there, between hits
    of one turn, and between end-of-turn effects. `eot[n - 1]` lists the HP
    changes at the end of turn n (not after the last), applied one at a time:
    HP is capped at max_hp and can faint after each. Then Harvest may restore
    an eaten berry: a p/q chance multiplies every count by q, p ways regrown.

    The states are (HP left, berry held), so combinations that leave the same
    HP are counted together -- the same totals as playing out each one.
    """

    def eat_berry(states):
        if berry is None:
            return states
        out = {}
        for (left, held), count in states.items():
            if held and berry.eats_at * left <= max_hp:
                left, held = min(max_hp, left + berry.heal), False
            out[(left, held)] = out.get((left, held), 0) + count
        return out

    def harvest(states):
        p, q = berry.regrow.numerator, berry.regrow.denominator
        out = {}

        def add(key, count):
            if count:
                out[key] = out.get(key, 0) + count

        for (left, held), count in states.items():
            if held:
                add((left, True), count * q)
            else:
                add((left, True), count * p)  # regrown
                add((left, False), count * (q - p))
        return eat_berry(out)

    states = eat_berry({(hp, berry is not None): 1})
    total = 1
    for turn_no, turn in enumerate(turns, 1):
        for dist in turn:
            total *= len(dist)
            hit = {}
            for (left, held), count in states.items():
                for roll in dist:
                    if roll < left:
                        key = (left - roll, held)
                        hit[key] = hit.get(key, 0) + count
            states = eat_berry(hit)
        if turn_no == len(turns):
            break
        for change in eot[turn_no - 1] if turn_no <= len(eot) else ():
            after = {}
            for (left, held), count in states.items():
                left = min(max_hp, left + change)
                if left > 0:
                    after[(left, held)] = after.get((left, held), 0) + count
            states = eat_berry(after)
        if berry is not None and berry.regrow:
            states = harvest(states)
            total *= berry.regrow.denominator
    return sum(states.values()), total


def turn_odds(turn, max_hp, chip, holder, hits):
    """(odds, effects) for `turn` (one turn's hit distributions) landing `hits`
    times on `holder` (an effects.Holder) at `max_hp - chip`, with its berry
    and end-of-turn effects in between. `effects` names what came into play."""
    held = effects.berry(holder, max_hp)
    eot = [effects.residuals(holder, max_hp, n) for n in range(1, hits)]
    eaten_early = held and held.eats_at * (max_hp - chip) <= max_hp  # by the chip
    came_into_play = []
    if held and (hits > 1 or len(turn) > 1 or eaten_early):
        came_into_play.append(held.name)
    if eot:
        came_into_play += [name for name, _ in eot[0]]
        if held and held.regrow:
            came_into_play.append("Harvest")
    changes = [[change for _, change in turn_end] for turn_end in eot]
    odds = survival_odds([turn] * hits, max_hp - chip, max_hp, held, changes)
    return odds, came_into_play


def meets_survival(odds, survive_rolls) -> bool:
    """True if `odds` survives at least `survive_rolls` out of 16. At 16 this
    is exactly "the max roll (summed across attackers) is below HP"."""
    surviving, total = odds
    return surviving * 16 >= survive_rolls * total


def prior_damage(hp, pct) -> int:
    """HP already lost before the hit, rounded down like hazard and recoil
    damage (12.5% is Stealth Rock's floor(HP / 8))."""
    return math.floor(hp * pct / 100)
