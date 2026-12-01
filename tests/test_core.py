"""Unit tests for the rules, survival odds, set parsing and the bridge."""

import unittest
from fractions import Fraction
from math import comb
from unittest import mock

from optimiser import build
from optimiser.bridge import calc_damage, calc_speed, use_mechanics
from optimiser.effects import Berry
from optimiser.errors import CalcError
from optimiser.rules import (
    NATURE_EFFECTS,
    NATURES,
    PER_STAT_CAP,
    TOTAL_CAP,
    iter_spreads,
    max_total,
    nature_modifier,
)
from optimiser.sets import parse_showdown_set, set_overrides
from optimiser.survival import Hit, hits_of, meets_survival, survival_odds, turn_max

SITRUS = Berry("Sitrus Berry", eats_at=2, heal=25)  # on a 100-HP defender
OCCA = Berry("Occa Berry", eats_at=None, heal=0)


class IterSpreadsTest(unittest.TestCase):
    def check(self, existing, stats_used, total):
        spreads = list(iter_spreads(existing, stats_used, total))
        for spread, deltas in spreads:
            self.assertEqual(sum(deltas.values()), total)
            self.assertTrue(all(v <= PER_STAT_CAP for v in spread.values()))
            self.assertLessEqual(sum(spread.values()), TOTAL_CAP)
            for stat, d in deltas.items():
                self.assertGreaterEqual(d, 0)
                self.assertEqual(spread[stat], existing[stat] + d)
        return spreads

    def test_one_stat_counts(self):
        existing = {"hp": 0, "def": 0}
        self.assertEqual(len(self.check(existing, ["def"], 0)), 1)
        self.assertEqual(len(self.check(existing, ["def"], 20)), 21)
        # 40 split two ways with each half <= 32: def in 8..32
        self.assertEqual(len(self.check(existing, ["def"], 40)), 25)
        self.assertEqual(len(self.check(existing, ["def"], 64)), 1)
        self.assertEqual(len(self.check(existing, ["def"], 65)), 0)

    def test_two_stat_counts(self):
        existing = {"hp": 0, "def": 0, "spd": 0}
        self.assertEqual(len(self.check(existing, ["def", "spd"], 10)), comb(12, 2))
        self.assertGreater(len(self.check(existing, ["def", "spd"], 66)), 0)
        self.assertEqual(len(self.check(existing, ["def", "spd"], 67)), 0)

    def test_existing_sp_respected(self):
        existing = {"hp": 30, "spd": 10}
        spreads = self.check(existing, ["spd"], 10)
        # HP can only take 0..2 more
        self.assertEqual(len(spreads), 3)

    def test_order_is_stat_outer(self):
        existing = {"hp": 0, "def": 0, "spd": 0}
        deltas = [d for _, d in iter_spreads(existing, ["def", "spd"], 2)]
        self.assertEqual(
            [(d["def"], d["spd"]) for d in deltas],
            [(0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (2, 0)],
        )

    def test_fixed_sp_counts_toward_total(self):
        existing = {"hp": 0, "def": 0}
        # 40 SP elsewhere leaves 26 for HP + Def
        self.assertEqual(len(self.check_fixed(existing, ["def"], 26, 40)), 27)
        self.assertEqual(len(list(iter_spreads(existing, ["def"], 27, 40))), 0)

    def check_fixed(self, existing, stats_used, total, fixed):
        spreads = list(iter_spreads(existing, stats_used, total, fixed))
        for spread, _ in spreads:
            self.assertLessEqual(sum(spread.values()) + fixed, TOTAL_CAP)
        return spreads


class MaxTotalTest(unittest.TestCase):
    def test_one_stat_tops_out_at_64(self):
        self.assertEqual(max_total({"hp": 0, "def": 0}), 64)
        self.assertEqual(max_total({"hp": 20, "def": 20}), 24)

    def test_two_stats_top_out_at_66(self):
        self.assertEqual(max_total({"hp": 0, "def": 0, "spd": 0}), 66)
        self.assertEqual(max_total({"hp": 30, "def": 10, "spd": 10}), 16)

    def test_fixed_sp_count_toward_66(self):
        self.assertEqual(max_total({"hp": 0, "def": 0}, fixed=40), 26)
        self.assertEqual(max_total({"hp": 0, "def": 0}, fixed=34), 32)
        self.assertEqual(max_total({"hp": 0, "def": 0, "spd": 0}, fixed=2), 64)


class SurvivalTest(unittest.TestCase):
    def test_odds_convolve_independent_hits(self):
        # sums 2, 3, 3, 4 -> three of four combinations stay below 4
        self.assertEqual(survival_odds([[[1, 2], [1, 2]]], 4), (3, 4))
        self.assertEqual(survival_odds([[[10]]], 10), (0, 1))
        self.assertEqual(survival_odds([[[0]]], 1), (1, 1))

    def test_sitrus_heals_once_at_half(self):
        # 100 HP: a 50 leaves exactly half -> Sitrus heals 25 -> survives 74
        self.assertEqual(survival_odds([[[50]], [[74]]], 100, 100, SITRUS), (1, 1))
        self.assertEqual(survival_odds([[[50]], [[74]]], 100, 100), (0, 1))
        # 49 leaves 51 (> half): no berry yet, so the second 51 KOs
        self.assertEqual(survival_odds([[[49]], [[51]]], 100, 100, SITRUS), (0, 1))
        # one berry only: 50 -> heal to 75, 40 -> 35 (no second heal), 35 KOs
        self.assertEqual(
            survival_odds([[[50]], [[40]], [[35]]], 100, 100, SITRUS), (0, 1)
        )

    def test_sitrus_already_eaten_after_prior_damage(self):
        # prior damage left 40 of 100 HP: the berry has already healed to 65
        self.assertEqual(survival_odds([[[60]]], 40, 100, SITRUS), (1, 1))

    def test_end_of_turn_effects_apply_one_at_a_time(self):
        # 5 HP left: sand (-6) KOs before Leftovers (+6) can heal
        self.assertEqual(
            survival_odds([[[95]], [[0]]], 100, 100, eot=[[-6, 6]]), (0, 1)
        )
        # 98 HP: Grassy Terrain's +6 is capped at 100, then poison's -12
        # leaves 88 (not 92), and 89 KOs
        self.assertEqual(
            survival_odds([[[2]], [[89]]], 100, 100, eot=[[6, -12]]), (0, 1)
        )
        # sand leaves 50 of 100: the berry heals before Leftovers
        self.assertEqual(
            survival_odds([[[44]], [[80]]], 100, 100, SITRUS, [[-6, 6]]), (1, 1)
        )

    def test_sitrus_between_hits_of_one_turn(self):
        self.assertEqual(survival_odds([[[60], [60]]], 100, 100, SITRUS), (1, 1))

    def test_end_of_turn_between_turns_only(self):
        # Leftovers-style +6 lets 50 + 55 survive at 100 HP
        self.assertEqual(survival_odds([[[50]], [[55]]], 100, 100, eot=[[6]]), (1, 1))
        self.assertEqual(survival_odds([[[50]], [[55]]], 100, 100), (0, 1))
        # chip that KOs at end of turn 1
        self.assertEqual(survival_odds([[[95]], [[0]]], 100, 100, eot=[[-6]]), (0, 1))
        # toxic-style chip that grows each turn: 100 -> 60 -> 54 -> 14 -> 2 ->
        # KO by the last 2
        toxic = [[-6], [-12]]
        self.assertEqual(
            survival_odds([[[40]], [[40]], [[2]]], 100, 100, eot=toxic), (0, 1)
        )

    def test_berry_threshold_and_heal_come_from_the_berry(self):
        # a pinch berry (1/4) isn't eaten at 30 of 100 HP; at 25 it heals 33
        figy = Berry("Figy Berry", eats_at=4, heal=33)
        self.assertEqual(survival_odds([[[70], [30]]], 100, 100, figy), (0, 1))
        self.assertEqual(survival_odds([[[75], [57]]], 100, 100, figy), (1, 1))

    def test_lost_item_changes_later_hits(self):
        # an Occa-style first hit: 30 while held (eats it), then hits use the
        # no-item rolls: 100 -> 70 -> 10 survives; at 60 HP the second 60 KOs
        turn = [Hit([30], [60], eats=True), Hit([30], [60])]
        self.assertEqual(survival_odds([turn], 100, 100, OCCA), (1, 1))
        self.assertEqual(survival_odds([turn], 90, 100, OCCA), (0, 1))
        # Cheek Pouch heals as the berry is eaten, before that hit's damage
        cheek_pouch = Berry("Occa Berry", None, 33)
        self.assertEqual(survival_odds([turn], 60, 100, cheek_pouch), (1, 1))

    def test_knock_off_removes_the_item_before_a_berry_is_eaten(self):
        # 100 HP: Knock Off leaves 50 -- the Sitrus would trigger, but it's
        # knocked off first (as in Showdown), so the next 50 KOs
        knock_off = Hit([50], knocks=True)
        self.assertEqual(survival_odds([[knock_off, [50]]], 100, 100, SITRUS), (0, 1))
        self.assertEqual(survival_odds([[[50], [50]]], 100, 100, SITRUS), (1, 1))
        # a knocked-off berry can't be Harvested back
        harvest = Berry("Sitrus Berry", 2, 25, regrow=Fraction(1))
        turns = [[knock_off], [[50]]]
        self.assertEqual(survival_odds(turns, 100, 100, harvest), (0, 1))

    def test_end_of_turn_steps_follow_the_item(self):
        # Leftovers (+6 while held): knocked off by the first hit, so it
        # doesn't heal, and 50 + 50 KOs; still held, 50 + 6 survives 50
        leftovers = [[(6, 0)]]
        turns = [[Hit([50], knocks=True)], [[50]]]
        self.assertEqual(survival_odds(turns, 100, 100, eot=leftovers), (0, 1))
        turns = [[[50]], [[50]]]
        self.assertEqual(survival_odds(turns, 100, 100, eot=leftovers), (1, 1))

    def test_hits_of_marks_the_eating_hit(self):
        result = {
            "rolls": [[30], [30]],
            "noItemRolls": [[60], [60]],
            "eatsItem": True,
            "knocksOff": False,
        }
        self.assertEqual(
            hits_of(result, OCCA), [Hit([30], [60], eats=True), Hit([30], [60])]
        )
        # a berry that can't be eaten (another attacker's Unnerve) never cuts
        self.assertEqual(hits_of(result, None), [Hit([60], [60]), Hit([30], [60])])
        # only the first hit of a sum-mode turn gets the cut
        self.assertEqual(turn_max([result, result], OCCA), [30 + 60, 60 + 60])

    def test_harvest_weighs_both_outcomes_exactly(self):
        # 50 eats the berry (-> 75), 40 -> 35; Harvest regrows it half the
        # time, and only then does the berry save it from the final 50
        harvest = Berry("Sitrus Berry", 2, 25, regrow=Fraction(1, 2))
        turns = [[[50], [40]], [[50]]]
        self.assertEqual(survival_odds(turns, 100, 100, harvest), (1, 2))
        sun = Berry("Sitrus Berry", 2, 25, regrow=Fraction(1))
        self.assertEqual(survival_odds(turns, 100, 100, sun), (1, 1))

    def test_multi_turn_counts_every_combination(self):
        # two turns of a 2-roll hit at 10 HP: sums 8, 9, 9, 10 -> 3 of 4 survive
        self.assertEqual(survival_odds([[[4, 5]], [[4, 5]]], 10, 10), (3, 4))

    def test_meets_survival_threshold(self):
        self.assertTrue(meets_survival((3, 4), 12))  # 75% == 12/16
        self.assertFalse(meets_survival((3, 4), 13))
        self.assertTrue(meets_survival((16, 16), 16))
        self.assertFalse(meets_survival((15, 16), 16))

    def test_sixteen_matches_max_roll(self):
        rolls = [list(range(80, 96)), list(range(40, 56))]
        for hp in range(130, 160):
            odds = survival_odds([rolls], hp)
            self.assertEqual(meets_survival(odds, 16), 95 + 55 < hp)


class NatureTest(unittest.TestCase):
    def test_every_nature_covered(self):
        self.assertLessEqual(set(NATURE_EFFECTS), NATURES)
        neutral = NATURES - set(NATURE_EFFECTS)
        self.assertEqual(neutral, {"Bashful", "Docile", "Hardy", "Quirky", "Serious"})
        # each stat is raised by four natures and lowered by four
        for stat in ("atk", "def", "spa", "spd", "spe"):
            mods = [nature_modifier(n, stat) for n in NATURES]
            self.assertEqual((mods.count(1), mods.count(-1)), (4, 4))

    def test_modifier(self):
        self.assertEqual(nature_modifier("Jolly", "spe"), 1)
        self.assertEqual(nature_modifier("Jolly", "spa"), -1)
        self.assertEqual(nature_modifier("Jolly", "atk"), 0)
        self.assertEqual(nature_modifier("Serious", "spe"), 0)


class ShowdownSetTest(unittest.TestCase):
    def test_sp_format(self):
        parsed = parse_showdown_set("""
            Garchomp @ Rocky Helmet
            Ability: Rough Skin
            Level: 50
            SPs: 2 HP / 32 Atk / 32 Spe
            Jolly Nature
            - Earthquake
            """)
        self.assertEqual(
            parsed,
            {
                "name": "Garchomp",
                "item": "Rocky Helmet",
                "ability": "Rough Skin",
                "nature": "Jolly",
                "sp": {"hp": 2, "atk": 32, "spe": 32},
            },
        )

    def test_ev_line_holding_champions_sp(self):
        parsed = parse_showdown_set("Incineroar\nEVs: 32 HP / 2 Def / 32 SpD")
        self.assertEqual(parsed["sp"], {"hp": 32, "def": 2, "spd": 32})

    def test_mainline_evs_nickname_and_gender(self):
        parsed = parse_showdown_set(
            "Chompy (Garchomp) (F) @ Choice Scarf\n"
            "Ability: Rough Skin\n"
            "Tera Type: Fire\n"
            "EVs: 4 HP / 252 Atk / 252 Spe\n"
            "Jolly Nature\n"
            "IVs: 0 SpA\n"
        )
        self.assertEqual(parsed["name"], "Garchomp")
        self.assertEqual(parsed["item"], "Choice Scarf")
        # at level 50, 4 EVs = 1 SP and 252 EVs = 32 SP (the same stat)
        self.assertEqual(parsed["sp"], {"hp": 1, "atk": 32, "spe": 32})

    def test_bare_species_and_overrides(self):
        overrides = set_overrides(
            "Iron Hands (M)\nSPs: 32 HP / 32 Atk / 2 Def", ("hp", "def")
        )
        # no item/ability/nature in the set -> those config fields are kept
        self.assertEqual(overrides, {"name": "Iron Hands", "sp": {"atk": 32}})


class BuildBulkTest(unittest.TestCase):
    def test_cheapest_checks_every_hp_and_stat_pair(self):
        # a Sitrus Berry can make less HP survive where more doesn't (the
        # berry triggers in time): here 10 HP / 0 Def passes, 11-29 HP fail
        def passes(goals, base, nature, sp, field):
            return sp["hp"] == 10 or sp["hp"] >= 30

        goal = {"kind": "survive", "stats": ["hp", "def"]}
        with mock.patch.object(build, "passes", passes):
            spread = build.cheapest([goal], ["hp", "def"], None, "Serious", None)
        self.assertEqual(spread, {"hp": 10, "def": 0})


class BridgeTest(unittest.TestCase):
    ATTACKER = {"name": "Garchomp", "sp": {"atk": 32}}
    DEFENDER = {"name": "Corviknight", "sp": {}}

    def setUp(self):
        use_mechanics({})  # Champions

    def test_unknown_name_raises_and_bridge_survives(self):
        with self.assertRaisesRegex(
            CalcError, "unknown move 'Earthquak' -- did you mean 'Earthquake'?"
        ):
            calc_damage(self.ATTACKER, self.DEFENDER, {"name": "Earthquak"}, {})
        with self.assertRaisesRegex(CalcError, "unknown Pokémon 'Corviknite'"):
            calc_damage(
                self.ATTACKER, {"name": "Corviknite"}, {"name": "Earthquake"}, {}
            )
        # the bridge process is still alive for the next request
        result = calc_damage(self.ATTACKER, self.DEFENDER, {"name": "Stone Edge"}, {})
        self.assertGreater(result["max"], 0)

    def test_speed_applies_nature_sp_and_item(self):
        # base 102 + 20 + 32 SP = 154; Jolly 1.1x = 169; Choice Scarf 1.5x = 253
        jolly = {"name": "Garchomp", "nature": "Jolly", "sp": {"spe": 32}}
        self.assertEqual(calc_speed(jolly, {}), 169)
        self.assertEqual(calc_speed({**jolly, "item": "Choice Scarf"}, {}), 253)

    def test_sp_give_the_same_stats_in_both_mechanics(self):
        jolly = {"name": "Garchomp", "nature": "Jolly", "sp": {"hp": 32, "spe": 32}}
        move = {"name": "Earthquake"}
        for names in ({}, {"species": ["Flutter Mane"]}):  # Champions, then SV
            use_mechanics(names)
            self.assertEqual(calc_speed(jolly, {}), 169)
            # base 108 + 32 SP + 75
            hp = calc_damage(self.ATTACKER, jolly, move, {})["defenderMaxHp"]
            self.assertEqual(hp, 215)

    def test_mechanics_fall_back_to_sv_for_a_name_champions_lacks(self):
        legal = {"species": ["Garchomp"], "items": ["Sitrus Berry"]}
        self.assertEqual(use_mechanics(legal), [])
        names = {
            "species": ["flutter mane", "Garchomp", "Flutter Mane"],
            "items": ["Choice Band"],
            "moves": ["Moonblast", "Not A Move"],
        }
        self.assertEqual(use_mechanics(names), ["Flutter Mane", "Choice Band"])
        # SV names now work; back on Champions they're unknown
        self.assertGreater(calc_speed({"name": "Flutter Mane"}, {}), 0)
        use_mechanics({})
        with self.assertRaisesRegex(CalcError, "unknown Pokémon 'Flutter Mane'"):
            calc_speed({"name": "Flutter Mane"}, {})

    def test_names_in_any_case_take_effect(self):
        # @smogon/calc compares item / ability names exactly, so the bridge
        # must pass on the official spelling
        def hit(item, ability):
            attacker = {**self.ATTACKER, "item": item, "ability": ability}
            return calc_damage(attacker, self.DEFENDER, {"name": "stone edge"}, {})

        official = hit("Life Orb", "Hustle")
        self.assertEqual(hit("life orb", "hustle")["rolls"], official["rolls"])
        self.assertGreater(official["max"], hit(None, None)["max"])

    def test_holder_facts_use_official_names(self):
        move = {"name": "Earthquake"}
        sitrus = {**self.DEFENDER, "item": "sitrus berry", "status": "tox"}
        result = calc_damage(self.ATTACKER, sitrus, move, {})
        self.assertEqual(
            result["holder"],
            {
                "types": ["Flying", "Steel"],
                "item": "Sitrus Berry",
                "ability": "Pressure",
                "status": "tox",
                "grounded": False,
            },
        )
        self.assertFalse(result["unnerve"])
        unnerve = {**self.ATTACKER, "ability": "unnerve"}
        self.assertTrue(calc_damage(unnerve, sitrus, move, {})["unnerve"])

    def test_resist_berry_rolls_with_and_without_it(self):
        fire = {"name": "Charizard", "sp": {"spa": 32}}
        scizor = {"name": "Scizor", "item": "Occa Berry"}
        move = {"name": "Flamethrower"}
        result = calc_damage(fire, scizor, move, {}, no_item=True)
        self.assertTrue(result["eatsItem"])
        # the berry halves the hit; without it, the full damage
        self.assertAlmostEqual(
            result["max"] / max(result["noItemRolls"][0]), 0.5, delta=0.01
        )
        # Unnerve on the attacker: the calc doesn't cut, nothing is eaten
        unnerve = calc_damage({**fire, "ability": "Unnerve"}, scizor, move, {})
        self.assertFalse(unnerve["eatsItem"])
        self.assertNotIn("noItemRolls", calc_damage(fire, scizor, move, {}))

    def test_rolls_without_the_item_use_official_names(self):
        fire = {"name": "Charizard", "sp": {"spa": 32}}
        move = {"name": "Flamethrower"}
        mamoswine = {"name": "Mamoswine", "item": "Occa Berry"}

        def without_item(ability):
            defender = {**mamoswine, "ability": ability}
            return calc_damage(fire, defender, move, {}, no_item=True)["noItemRolls"]

        # Thick Fat still halves the hit once the berry is gone
        self.assertEqual(without_item("thick fat"), without_item("Thick Fat"))
        self.assertLess(max(without_item("Thick Fat")[0]), max(without_item(None)[0]))

    def test_knock_off_flags_a_removable_item(self):
        kingambit = {"name": "Kingambit", "sp": {"atk": 32}}
        move = {"name": "Knock Off"}
        sitrus = {"name": "Gholdengo", "item": "Sitrus Berry"}
        result = calc_damage(kingambit, sitrus, move, {}, no_item=True)
        self.assertTrue(result["knocksOff"])
        # 1.5x with an item to knock off, 1x once it's gone
        self.assertGreater(result["max"], max(result["noItemRolls"][0]))
        bare = {"name": "Gholdengo"}
        self.assertFalse(calc_damage(kingambit, bare, move, {})["knocksOff"])
        sticky = {**sitrus, "ability": "Sticky Hold"}
        self.assertFalse(calc_damage(kingambit, sticky, move, {})["knocksOff"])
        other = calc_damage(kingambit, sitrus, {"name": "Kowtow Cleave"}, {})
        self.assertFalse(other["knocksOff"])

    def test_knock_off_leaves_a_mega_stone(self):
        kingambit = {"name": "Kingambit", "sp": {"atk": 32}}
        mega = {"name": "Garchomp-Mega", "item": "Garchompite"}
        result = calc_damage(kingambit, mega, {"name": "Knock Off"}, {})
        self.assertFalse(result["knocksOff"])

    def test_photon_geyser_uses_the_higher_attacking_stat(self):
        use_mechanics({"species": ["Necrozma"]})  # not in Champions
        necrozma = {"name": "Necrozma", "nature": "Adamant", "sp": {"atk": 32}}
        result = calc_damage(necrozma, self.DEFENDER, {"name": "Photon Geyser"}, {})
        self.assertEqual(
            (result["offensiveStat"], result["defensiveStat"]), ("atk", "def")
        )

    def test_immunity_is_zero_damage(self):
        result = calc_damage(self.ATTACKER, self.DEFENDER, {"name": "Earthquake"}, {})
        self.assertEqual(result["max"], 0)


if __name__ == "__main__":
    unittest.main()
