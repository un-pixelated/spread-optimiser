"""Exact survival odds over damage rolls, the defender's item and end-of-turn
effects (the rules themselves live in effects.py)."""

import math
from dataclasses import dataclass

from . import effects

# What the defender's item is doing: still held, eaten (a berry, which
# Harvest can regrow), or knocked off (gone for good).
HELD, EATEN, GONE = "held", "eaten", "gone"


@dataclass(frozen=True)
class Hit:
    """One hit's equally likely rolls while the defender still holds its item,
    its rolls once the item is gone (None: the same), whether it eats a held
    resist berry (the calc's rolls already include the berry's cut), and
    whether it knocks the item off (Knock Off)."""

    rolls: list[int]
    lost: list[int] | None = None
    eats: bool = False
    knocks: bool = False


def hits_of(result, berry) -> list[Hit]:
    """A bridge damage response as hits. With the item tracked (`noItemRolls`)
    each hit also has its rolls without it; the first hit eats a resist berry
    the calc says it weakens -- unless `berry` (the defender's, from
    effects.berry()) is None because it can't be eaten (another attacker's
    Unnerve, which the calc can't see), so it never weakens anything -- and
    the last knocks the item off if the move does."""
    lost = result.get("noItemRolls")
    hits = []
    for i, rolls in enumerate(result["rolls"]):
        gone = lost[i] if lost else None
        eats = i == 0 and result["eatsItem"]
        if eats and berry is None:
            rolls, eats = gone, False
        knocks = i == len(result["rolls"]) - 1 and result["knocksOff"]
        hits.append(Hit(rolls, gone, eats, knocks))
    return hits


def turn_max(results, berry) -> list[int]:
    """Each result's most damage in one pass through `results` in order:
    once a hit eats or knocks off the item, later hits use their rolls
    without it."""
    if not any("noItemRolls" in result for result in results):
        return [result["max"] for result in results]  # nothing to lose
    held, out = True, []
    for result in results:
        damage = 0
        for hit in hits_of(result, berry):
            damage += max(hit.rolls if held or hit.lost is None else hit.lost)
            held = held and not (hit.eats or hit.knocks)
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
    got it there, between hits of one turn, and between end-of-turn effects
    (as on cartridge; effects.py notes where Showdown differs).
    A resist berry is eaten by the first Hit that `eats` it, as the damage is
    worked out, so a Cheek Pouch heal lands before that damage. A Hit that
    `knocks` removes a held item after its damage but before a berry could be
    eaten, as in Showdown. Once the item is gone, hits use their `lost` rolls.

    `eot[n - 1]` lists the HP changes at the end of turn n (not after the
    last), applied one at a time -- each an int, or a (while held, once gone)
    pair: HP is capped at max_hp and can faint after each. Then Harvest may
    restore an eaten (not knocked-off) berry: a p/q chance multiplies every
    count by q, p ways regrown.

    The states are (HP left, item), so combinations that leave the same HP
    are counted together -- the same totals as playing out each one.
    """

    def eat_berry(states):
        if berry is None or berry.eats_at is None:
            return states
        out = {}
        for (left, item), count in states.items():
            if item == HELD and berry.eats_at * left <= max_hp:
                left, item = min(max_hp, left + berry.heal), EATEN
            out[(left, item)] = out.get((left, item), 0) + count
        return out

    def harvest(states):
        p, q = berry.regrow.numerator, berry.regrow.denominator
        out = {}

        def add(key, count):
            if count:
                out[key] = out.get(key, 0) + count

        for (left, item), count in states.items():
            if item == EATEN:
                add((left, HELD), count * p)  # regrown
                add((left, EATEN), count * (q - p))
            else:
                add((left, item), count * q)
        return eat_berry(out)

    states = eat_berry({(hp, HELD): 1})
    total = 1
    for turn_no, turn in enumerate(turns, 1):
        for hit in turn:
            if not isinstance(hit, Hit):
                hit = Hit(hit)
            total *= len(hit.rolls)
            out = {}
            for (left, item), count in states.items():
                rolls = hit.rolls if item == HELD or hit.lost is None else hit.lost
                if item == HELD and hit.eats:
                    left, item = min(max_hp, left + berry.heal), EATEN
                after = GONE if item == HELD and hit.knocks else item
                for roll in rolls:
                    if roll < left:
                        key = (left - roll, after)
                        out[key] = out.get(key, 0) + count
            states = eat_berry(out)
        if turn_no == len(turns):
            break
        for step in eot[turn_no - 1] if turn_no <= len(eot) else ():
            after = {}
            for (left, item), count in states.items():
                change = step if isinstance(step, int) else step[item != HELD]
                left = min(max_hp, left + change)
                if left > 0:
                    after[(left, item)] = after.get((left, item), 0) + count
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
    berry = effects.berry(holder, max_hp)
    turn = [hit for result in results for hit in hits_of(result, berry)]
    eaten_early = (  # by the prior damage
        berry and berry.eats_at and berry.eats_at * (max_hp - chip) <= max_hp
    )
    came_into_play = []
    if berry and (hits > 1 or len(turn) > 1 or eaten_early):
        if berry.eats_at or any(hit.eats for hit in turn):
            came_into_play.append(berry.name)
    # a knock matters if anything hits after it
    if any(hit.knocks for hit in (turn[:-1] if hits == 1 else turn)):
        came_into_play.append("Knock Off")
    if hits > 1:
        came_into_play += [name for name, _ in effects.residuals(holder, max_hp, 1)]
        if berry and berry.regrow:
            came_into_play.append("Harvest")
    eot = [effects.residual_steps(holder, max_hp, n) for n in range(1, hits)]
    odds = survival_odds([turn] * hits, max_hp - chip, max_hp, berry, eot)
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
