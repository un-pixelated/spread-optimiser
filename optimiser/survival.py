"""Exact survival odds over damage rolls, the defender's item and end-of-turn
effects (the rules themselves live in effects.py)."""

import math
from dataclasses import dataclass

from . import effects


@dataclass(frozen=True)
class Hit:
    """One hit's equally likely rolls while the defender still holds its item,
    its rolls once the item is gone (None: the same), and whether it eats a
    held resist berry (the calc's rolls already include the berry's cut)."""

    rolls: list[int]
    lost: list[int] | None = None
    eats: bool = False


def hits_of(result, berry) -> list[Hit]:
    """A bridge damage response as hits. With the item tracked (`noItemRolls`)
    each hit also has its rolls without it, and the first hit eats a resist
    berry the calc says it weakens -- unless `berry` (the defender's, from
    effects.berry()) is None because it can't be eaten (another attacker's
    Unnerve, which the calc can't see), so it never weakens anything."""
    lost = result.get("noItemRolls")
    hits = []
    for i, rolls in enumerate(result["rolls"]):
        gone = lost[i] if lost else None
        eats = i == 0 and result["eatsItem"]
        if eats and berry is None:
            rolls, eats = gone, False
        hits.append(Hit(rolls, gone, eats))
    return hits


def turn_max(results, berry) -> list[int]:
    """Each result's most damage in one pass through `results` in order:
    once a hit eats the berry, later hits use their rolls without it."""
    if not any("noItemRolls" in result for result in results):
        return [result["max"] for result in results]  # nothing to lose
    held, out = True, []
    for result in results:
        damage = 0
        for hit in hits_of(result, berry):
            damage += max(hit.rolls if held or hit.lost is None else hit.lost)
            held = held and not hit.eats
        out.append(damage)
    return out


def survival_odds(turns, hp, max_hp=None, berry=None, eot=()):
    """(surviving, total): of every equally likely outcome, how many leave the
    defender standing after the last hit. Exact integer counts, so a multi-hit
    check never depends on float rounding.

    `turns` is a list of turns, each a list of independent hits (Hits, or
    plain lists of equally likely rolls); the defender starts at `hp`, holding
    its item. A healing `berry` (an effects.Berry) is eaten as soon as HP is
    at or below its threshold -- before the first hit if prior damage already
    got it there, between hits of one turn, and between end-of-turn effects.
    A resist berry is eaten by the first Hit that `eats` it, as the damage is
    worked out, so a Cheek Pouch heal lands before that damage. Once the item
    is gone, hits use their `lost` rolls. `eot[n - 1]` lists the HP changes at
    the end of turn n (not after the last), applied one at a time: HP is
    capped at max_hp and can faint after each. Then Harvest may restore an
    eaten berry: a p/q chance multiplies every count by q, p ways regrown.

    The states are (HP left, item held), so combinations that leave the same
    HP are counted together -- the same totals as playing out each one.
    """

    def eat_berry(states):
        if berry is None or berry.eats_at is None:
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

    states = eat_berry({(hp, True): 1})
    total = 1
    for turn_no, turn in enumerate(turns, 1):
        for hit in turn:
            if not isinstance(hit, Hit):
                hit = Hit(hit)
            total *= len(hit.rolls)
            out = {}
            for (left, held), count in states.items():
                rolls = hit.rolls if held or hit.lost is None else hit.lost
                if held and hit.eats:
                    left, held = min(max_hp, left + berry.heal), False
                for roll in rolls:
                    if roll < left:
                        key = (left - roll, held)
                        out[key] = out.get(key, 0) + count
            states = eat_berry(out)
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


def turn_odds(results, max_hp, chip, holder, hits):
    """(odds, effects) for one turn of bridge damage `results` (in order)
    landing `hits` times on `holder` (an effects.Holder) at `max_hp - chip`,
    with its item and end-of-turn effects in between. `effects` names what
    came into play."""
    held = effects.berry(holder, max_hp)
    turn = [hit for result in results for hit in hits_of(result, held)]
    eot = [effects.residuals(holder, max_hp, n) for n in range(1, hits)]
    eaten_early = (  # by the prior damage
        held and held.eats_at and held.eats_at * (max_hp - chip) <= max_hp
    )
    came_into_play = []
    if held and (hits > 1 or len(turn) > 1 or eaten_early):
        if held.eats_at or any(hit.eats for hit in turn):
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
