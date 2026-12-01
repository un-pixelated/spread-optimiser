"""survival_odds() against brute force: list every combination of rolls (and
of Harvest's regrow outcomes), play each one out step by step -- berries,
items lost mid-turn and all -- and count the survivors. The DP must match
exactly.

The DP groups combinations that leave the same HP (and berry state) instead
of following each one, which is what keeps 8+ hits tractable. Small cases are
cheap to enumerate, so this keeps a true brute-force check on it.
"""

import itertools
import math
import random
import unittest
from fractions import Fraction

from optimiser.effects import Berry
from optimiser.survival import Hit, survival_odds


def as_hit(hit) -> Hit:
    return hit if isinstance(hit, Hit) else Hit(hit)


def brute_force_odds(turns, hp, max_hp=None, berry=None, eot=()):
    """(surviving, total) by playing out every combination: one roll position
    per hit (its value depends on whether the item is still held), and at each
    turn end with a Harvest berry one more equally likely choice: q outcomes,
    p of them regrowing the berry."""
    hits = [as_hit(hit) for turn in turns for hit in turn]
    regrows = []
    if berry is not None and berry.regrow:
        p, q = berry.regrow.numerator, berry.regrow.denominator
        regrows = [[n < p for n in range(q)]] * (len(turns) - 1)
    surviving = sum(
        survives(picks, regrown, turns, hp, max_hp, berry, eot)
        for picks in itertools.product(*(range(len(hit.rolls)) for hit in hits))
        for regrown in itertools.product(*regrows)
    )
    total = math.prod(len(hit.rolls) for hit in hits)
    return surviving, total * math.prod(len(r) for r in regrows)


def survives(picks, regrown, turns, hp, max_hp, berry, eot) -> bool:
    """One combination, applied in order, with the rules the DP documents:
    a hit that eats a resist berry eats it (and heals, with Cheek Pouch)
    before its damage; a knocking hit removes a held item after its damage,
    before any berry check; once the item is gone hits use their lost rolls;
    a healing berry is eaten at its threshold after anything that changes HP;
    each turn end applies its changes one by one (held / gone values for
    pairs), then Harvest may regrow an eaten berry."""
    left, item = hp, "held"
    picks, regrown = iter(picks), iter(regrown)

    def eat_berry():
        nonlocal left, item
        if item == "held" and berry and berry.eats_at:
            if berry.eats_at * left <= max_hp:
                left, item = min(max_hp, left + berry.heal), "eaten"

    eat_berry()
    for turn_no, turn in enumerate(turns, 1):
        for hit in map(as_hit, turn):
            pick = next(picks)
            held = item == "held"
            roll = (hit.rolls if held or hit.lost is None else hit.lost)[pick]
            if held and hit.eats:
                left, item = min(max_hp, left + berry.heal), "eaten"
            left -= roll
            if left <= 0:
                return False
            if item == "held" and hit.knocks:
                item = "gone"
            eat_berry()
        if turn_no == len(turns):
            break
        for step in eot[turn_no - 1] if turn_no <= len(eot) else ():
            if not isinstance(step, int):
                step = step[0] if item == "held" else step[1]
            left = min(max_hp, left + step)
            if left <= 0:
                return False
            eat_berry()
        if berry is not None and berry.regrow and next(regrown):
            if item == "eaten":
                item = "held"
                eat_berry()
    return True


def random_berry(rng, max_hp):
    """None, or a healing berry (random threshold and heal) or a resist berry
    (eaten by a hit, sometimes healing like Cheek Pouch), maybe with Harvest."""
    if rng.random() < 0.3:
        return None
    regrow = rng.choice([Fraction(0), Fraction(0), Fraction(1, 2), Fraction(1)])
    heal = rng.randint(0, max_hp // 2)
    eats_at = rng.choice([2, 4, None])
    return Berry("Test Berry", eats_at, heal, regrow)


def random_hit(rng, max_hp, berry):
    """A hit of 1-5 rolls; sometimes different rolls once the item is gone,
    with a resist berry sometimes the hit that eats it, and sometimes a hit
    that knocks the item off."""

    def rolls(n):
        return sorted(rng.randint(0, max_hp * 2 // 3) for _ in range(n))

    n = rng.randint(1, 5)
    lost = rolls(n) if rng.random() < 0.5 else None
    eats = berry is not None and berry.eats_at is None and rng.random() < 0.5
    return Hit(rolls(n), lost, eats, knocks=rng.random() < 0.3)


def random_case(rng):
    """A small random scenario: 1-3 turns of 1-2 hits, sometimes a berry
    (Harvest too), item-dependent rolls, end-of-turn effects and prior
    damage. HP is kept small so exact thresholds and full-HP boundaries come
    up often."""
    max_hp = rng.randint(8, 40)
    berry = random_berry(rng, max_hp)
    turn = [random_hit(rng, max_hp, berry) for _ in range(rng.randint(1, 2))]
    turns = [turn] * rng.randint(1, 3)

    def step():  # a change, or (while the item is held, once it's gone)
        def change():
            return rng.randint(-max_hp // 4, max_hp // 4)

        return change() if rng.random() < 0.5 else (change(), change())

    eot = [[step() for _ in range(rng.randint(0, 3))] for _ in range(len(turns) - 1)]
    return {
        "turns": turns,
        "hp": rng.randint(1, max_hp),
        "max_hp": max_hp,
        "berry": berry,
        "eot": eot,
    }


class BruteForceTest(unittest.TestCase):
    def assert_matches(self, case):
        self.assertEqual(
            survival_odds(**case), brute_force_odds(**case), f"case: {case}"
        )

    def test_random_small_cases(self):
        rng = random.Random(2026)
        for _ in range(3000):
            self.assert_matches(random_case(rng))

    def test_full_sixteen_roll_hits(self):
        # real-shaped rolls (85-100% of a max), 2-3 hits of 16: up to 4,096 paths
        def rolls(top):
            return [top * (85 + i) // 100 for i in range(16)]

        def resisted(top):  # an Occa-style first hit: halved while held
            return Hit(rolls(top // 2), rolls(top), eats=True)

        sitrus = Berry("Sitrus Berry", 2, 50)
        harvest = Berry("Sitrus Berry", 2, 50, Fraction(1, 2))
        figy = Berry("Figy Berry", 4, 66)
        for berry, eot in [
            (None, []),
            (sitrus, []),
            (sitrus, [[-12, 12, 12]]),
            (harvest, [[-12]]),
            (figy, [[-25]]),
        ]:
            with self.subTest(berry=berry, eot=eot):
                self.assert_matches(
                    {
                        "turns": [[rolls(90), rolls(40)], [rolls(70)]],
                        "hp": 200,
                        "max_hp": 200,
                        "berry": berry,
                        "eot": eot,
                    }
                )
        # Knock Off into Sitrus + Harvest, Leftovers-style healing only while held
        knock_off = Hit(rolls(90), rolls(60), knocks=True)
        harvest = Berry("Sitrus Berry", 2, 50, Fraction(1, 2))
        self.assert_matches(
            {
                "turns": [[knock_off, Hit(rolls(70), rolls(75))]] * 2,
                "hp": 200,
                "max_hp": 200,
                "berry": harvest,
                "eot": [[(12, 0), -25]],
            }
        )
        # a resist berry cut only the first hit; Cheek Pouch heals as it's eaten
        occa = Berry("Occa Berry", None, 0)
        cheek_pouch = Berry("Occa Berry", None, 66, Fraction(1, 2))
        for berry in (occa, cheek_pouch):
            with self.subTest(berry=berry):
                self.assert_matches(
                    {
                        "turns": [[resisted(120), Hit(rolls(60), rolls(70))]] * 2,
                        "hp": 200,
                        "max_hp": 200,
                        "berry": berry,
                        "eot": [[-12]],
                    }
                )


if __name__ == "__main__":
    unittest.main()
