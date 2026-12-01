"""survival_odds() against brute force: list every roll combination, play each
one out hit by hit, and count the survivors. The DP must match exactly.

The DP groups combinations that leave the same HP (and berry state) instead
of following each one, which is what keeps 8+ hits tractable. Small cases are
cheap to enumerate, so this keeps a true brute-force check on it.
"""

import itertools
import math
import random
import unittest

from optimiser.survival import survival_odds


def brute_force_odds(turns, hp, max_hp=None, sitrus=False, eot=(), toxic=False):
    """(surviving, total) by playing out every combination of rolls."""
    dists = [dist for turn in turns for dist in turn]
    surviving = sum(
        survives(rolls, turns, hp, max_hp, sitrus, eot, toxic)
        for rolls in itertools.product(*dists)
    )
    return surviving, math.prod(len(dist) for dist in dists)


def survives(rolls, turns, hp, max_hp, sitrus, eot, toxic) -> bool:
    """One combination of rolls, applied in order, with the same rules the DP
    documents: Sitrus heals max_hp // 4 once at half HP or below; between
    turns each end-of-turn change applies in turn, then toxic's
    n * (max_hp // 16)."""
    left, berry = hp, sitrus
    rolls = iter(rolls)

    def eat_berry():
        nonlocal left, berry
        if berry and 2 * left <= max_hp:
            left, berry = min(max_hp, left + max_hp // 4), False

    eat_berry()
    for turn_no, turn in enumerate(turns, 1):
        for _ in turn:
            left -= next(rolls)
            if left <= 0:
                return False
            eat_berry()
        if turn_no == len(turns):
            break
        for change in [*eot, -turn_no * max(1, max_hp // 16)] if toxic else eot:
            left = min(max_hp, left + change)
            if left <= 0:
                return False
            eat_berry()
    return True


def random_case(rng):
    """A small random scenario: 1-3 turns of 1-2 hits, 1-5 rolls per hit,
    sometimes Sitrus, end-of-turn effects, toxic and prior damage. HP is kept
    small so exact-half and full-HP boundaries come up often."""
    max_hp = rng.randint(8, 40)
    turn = [
        sorted(rng.randint(0, max_hp * 2 // 3) for _ in range(rng.randint(1, 5)))
        for _ in range(rng.randint(1, 2))
    ]
    eot = [rng.randint(-max_hp // 4, max_hp // 4) for _ in range(rng.randint(0, 3))]
    return {
        "turns": [turn] * rng.randint(1, 3),
        "hp": rng.randint(1, max_hp),
        "max_hp": max_hp,
        "sitrus": rng.random() < 0.5,
        "eot": eot,
        "toxic": rng.random() < 0.3,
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

        for sitrus, eot, toxic in [
            (False, [], False),
            (True, [], False),
            (True, [-12, 6, 12], False),
            (True, [12], True),
        ]:
            with self.subTest(sitrus=sitrus, eot=eot, toxic=toxic):
                self.assert_matches(
                    {
                        "turns": [[rolls(90), rolls(40)], [rolls(70)]],
                        "hp": 200,
                        "max_hp": 200,
                        "sitrus": sitrus,
                        "eot": eot,
                        "toxic": toxic,
                    }
                )


if __name__ == "__main__":
    unittest.main()
