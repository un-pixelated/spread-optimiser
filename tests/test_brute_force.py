"""survival_odds() against brute force: list every combination of rolls (and
of Harvest's regrow outcomes), play each one out step by step, and count the
survivors. The DP must match exactly.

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
from optimiser.survival import survival_odds


def brute_force_odds(turns, hp, max_hp=None, berry=None, eot=()):
    """(surviving, total) by playing out every combination. Each turn end
    with a Harvest berry adds one more equally likely choice: q outcomes, p of
    them regrowing the berry."""
    dists = [dist for turn in turns for dist in turn]
    regrows = []
    if berry is not None and berry.regrow:
        p, q = berry.regrow.numerator, berry.regrow.denominator
        regrows = [[n < p for n in range(q)]] * (len(turns) - 1)
    surviving = sum(
        survives(rolls, regrown, turns, hp, max_hp, berry, eot)
        for rolls in itertools.product(*dists)
        for regrown in itertools.product(*regrows)
    )
    total = math.prod(len(dist) for dist in dists)
    return surviving, total * math.prod(len(r) for r in regrows)


def survives(rolls, regrown, turns, hp, max_hp, berry, eot) -> bool:
    """One combination, applied in order, with the rules the DP documents:
    the berry is eaten at its threshold after anything that changes HP; each
    turn end applies its changes one by one, then Harvest may regrow it."""
    left, held = hp, berry is not None
    rolls, regrown = iter(rolls), iter(regrown)

    def eat_berry():
        nonlocal left, held
        if held and berry.eats_at * left <= max_hp:
            left, held = min(max_hp, left + berry.heal), False

    eat_berry()
    for turn_no, turn in enumerate(turns, 1):
        for _ in turn:
            left -= next(rolls)
            if left <= 0:
                return False
            eat_berry()
        if turn_no == len(turns):
            break
        for change in eot[turn_no - 1] if turn_no <= len(eot) else ():
            left = min(max_hp, left + change)
            if left <= 0:
                return False
            eat_berry()
        if berry is not None and berry.regrow and next(regrown):
            held = True
            eat_berry()
    return True


def random_berry(rng, max_hp):
    """None, or a berry with a random threshold, heal and Harvest chance."""
    if rng.random() < 0.3:
        return None
    regrow = rng.choice([Fraction(0), Fraction(0), Fraction(1, 2), Fraction(1)])
    heal = rng.randint(1, max_hp // 2)
    return Berry("Test Berry", rng.choice([2, 4]), heal, regrow)


def random_case(rng):
    """A small random scenario: 1-3 turns of 1-2 hits, 1-5 rolls per hit,
    sometimes a berry (Harvest too), end-of-turn effects and prior damage. HP
    is kept small so exact thresholds and full-HP boundaries come up often."""
    max_hp = rng.randint(8, 40)
    turn = [
        sorted(rng.randint(0, max_hp * 2 // 3) for _ in range(rng.randint(1, 5)))
        for _ in range(rng.randint(1, 2))
    ]
    turns = [turn] * rng.randint(1, 3)
    eot = [
        [rng.randint(-max_hp // 4, max_hp // 4) for _ in range(rng.randint(0, 3))]
        for _ in range(len(turns) - 1)
    ]
    return {
        "turns": turns,
        "hp": rng.randint(1, max_hp),
        "max_hp": max_hp,
        "berry": random_berry(rng, max_hp),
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


if __name__ == "__main__":
    unittest.main()
