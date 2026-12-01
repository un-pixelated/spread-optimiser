"""Unit tests for the end-of-turn and berry rules in optimiser/effects.py."""

import unittest
from fractions import Fraction

from optimiser.effects import Berry, Holder, berry, residual_steps, residuals

HP = 160  # 1/16 = 10, 1/8 = 20, 1/4 = 40, 1/3 = 53


def mon(**facts) -> Holder:
    """A plain grounded Normal type, no item / ability / status / weather."""
    return Holder(
        **{
            "types": ("Normal",),
            "item": None,
            "ability": None,
            "status": None,
            "grounded": True,
            "weather": None,
            "terrain": None,
            **facts,
        }
    )


def eot(**facts) -> list[tuple[str, int]]:
    return residuals(mon(**facts), HP, 1)


class WeatherTest(unittest.TestCase):
    def test_sand_chips_unless_immune(self):
        self.assertEqual(eot(weather="Sand"), [("sandstorm", -10)])
        for immune in [
            {"types": ("Steel", "Flying")},
            {"ability": "Overcoat"},
            {"ability": "Sand Veil"},
            {"ability": "Magic Guard"},
            {"item": "Safety Goggles"},
        ]:
            with self.subTest(**immune):
                self.assertEqual(eot(weather="Sand", **immune), [])

    def test_klutz_switches_off_safety_goggles(self):
        self.assertEqual(
            eot(weather="Sand", item="Safety Goggles", ability="Klutz"),
            [("sandstorm", -10)],
        )

    def test_weather_abilities(self):
        self.assertEqual(eot(weather="Rain", ability="Rain Dish"), [("Rain Dish", 10)])
        self.assertEqual(
            eot(weather="Heavy Rain", ability="Dry Skin"), [("Dry Skin", 20)]
        )
        self.assertEqual(eot(weather="Sun", ability="Dry Skin"), [("Dry Skin", -20)])
        self.assertEqual(
            eot(weather="Harsh Sunshine", ability="Solar Power"),
            [("Solar Power", -20)],
        )
        self.assertEqual(eot(weather="Snow", ability="Ice Body"), [("Ice Body", 10)])
        self.assertEqual(eot(weather="Sun", ability="Rain Dish"), [])

    def test_utility_umbrella_hides_sun_and_rain_only(self):
        umbrella = {"item": "Utility Umbrella"}
        self.assertEqual(eot(weather="Rain", ability="Rain Dish", **umbrella), [])
        self.assertEqual(eot(weather="Sun", ability="Dry Skin", **umbrella), [])
        self.assertEqual(
            eot(weather="Snow", ability="Ice Body", **umbrella), [("Ice Body", 10)]
        )


class ResidualTest(unittest.TestCase):
    def test_grassy_terrain_heals_grounded_only(self):
        self.assertEqual(eot(terrain="Grassy"), [("Grassy Terrain", 10)])
        self.assertEqual(eot(terrain="Grassy", grounded=False), [])

    def test_leftovers_and_black_sludge(self):
        self.assertEqual(eot(item="Leftovers"), [("Leftovers", 10)])
        self.assertEqual(eot(item="Black Sludge"), [("Black Sludge", -20)])
        self.assertEqual(
            eot(item="Black Sludge", types=("Poison",)), [("Black Sludge", 10)]
        )
        self.assertEqual(eot(item="Black Sludge", ability="Magic Guard"), [])

    def test_klutz_switches_off_leftovers(self):
        self.assertEqual(eot(item="Leftovers", ability="Klutz"), [])

    def test_status_damage(self):
        self.assertEqual(eot(status="psn"), [("poison", -20)])
        self.assertEqual(eot(status="brn"), [("burn", -10)])
        self.assertEqual(eot(status="brn", ability="Heatproof"), [("burn", -5)])
        self.assertEqual(
            eot(status="tox", ability="Poison Heal"), [("Poison Heal", 20)]
        )
        self.assertEqual(eot(status="psn", ability="Magic Guard"), [])

    def test_toxic_floors_the_sixteenth_before_multiplying(self):
        # 202 HP: 12 per stage, so the second turn end costs 24 (not 25)
        toxic = mon(status="tox")
        self.assertEqual(residuals(toxic, 202, 1), [("toxic", -12)])
        self.assertEqual(residuals(toxic, 202, 2), [("toxic", -24)])

    def test_leech_seed_drains_an_eighth(self):
        self.assertEqual(eot(seeded=True), [("Leech Seed", -20)])
        self.assertEqual(eot(seeded=True, ability="Magic Guard"), [])
        self.assertEqual(eot(seeded=True, types=("Grass",)), [])

    def test_residual_steps_pair_held_and_lost_item(self):
        self.assertEqual(residual_steps(mon(item="Leftovers"), HP, 1), [(10, 0)])
        # losing Safety Goggles lets sand in; Leftovers and sand line up
        goggles = mon(item="Safety Goggles", weather="Sand")
        self.assertEqual(residual_steps(goggles, HP, 1), [(0, -10)])
        sand = mon(item="Leftovers", weather="Sand")
        self.assertEqual(residual_steps(sand, HP, 1), [(-10, -10), (10, 0)])

    def test_showdown_residual_order(self):
        # weather (1), Grassy Terrain (5.2), Leftovers (5.4), Leech Seed (8),
        # status (9-10)
        steps = eot(
            weather="Sand",
            terrain="Grassy",
            item="Leftovers",
            seeded=True,
            status="brn",
        )
        self.assertEqual(
            [name for name, _ in steps],
            ["sandstorm", "Grassy Terrain", "Leftovers", "Leech Seed", "burn"],
        )


class BerryTest(unittest.TestCase):
    def test_sitrus_and_oran(self):
        self.assertEqual(
            berry(mon(item="Sitrus Berry"), HP), Berry("Sitrus Berry", 2, 40)
        )
        self.assertEqual(berry(mon(item="Oran Berry"), HP), Berry("Oran Berry", 2, 10))
        self.assertIsNone(berry(mon(item="Leftovers"), HP))
        self.assertIsNone(berry(mon(), HP))

    def test_pinch_berries_and_gluttony(self):
        for name in [
            "Figy Berry",
            "Wiki Berry",
            "Mago Berry",
            "Aguav Berry",
            "Iapapa Berry",
        ]:
            with self.subTest(name):
                self.assertEqual(berry(mon(item=name), HP), Berry(name, 4, 53))
        self.assertEqual(
            berry(mon(item="Figy Berry", ability="Gluttony"), HP).eats_at, 2
        )
        # Gluttony changes nothing for Sitrus, which already triggers at half
        self.assertEqual(
            berry(mon(item="Sitrus Berry", ability="Gluttony"), HP).eats_at, 2
        )

    def test_ripen_and_cheek_pouch_add_healing(self):
        self.assertEqual(berry(mon(item="Sitrus Berry", ability="Ripen"), HP).heal, 80)
        self.assertEqual(berry(mon(item="Oran Berry", ability="Ripen"), HP).heal, 20)
        self.assertEqual(
            berry(mon(item="Sitrus Berry", ability="Cheek Pouch"), HP).heal, 40 + 53
        )

    def test_harvest_regrows_half_the_time_or_always_in_sun(self):
        harvest = {"item": "Sitrus Berry", "ability": "Harvest"}
        self.assertEqual(berry(mon(**harvest), HP).regrow, Fraction(1, 2))
        self.assertEqual(berry(mon(weather="Sun", **harvest), HP).regrow, 1)
        # Harvest checks the field's weather, so an umbrella doesn't matter
        umbrella = {**harvest, "weather": "Sun"}
        self.assertEqual(berry(mon(**umbrella), HP).regrow, 1)
        self.assertEqual(berry(mon(item="Sitrus Berry"), HP).regrow, 0)

    def test_resist_berries_are_eaten_by_a_hit(self):
        self.assertEqual(
            berry(mon(item="Occa Berry"), HP), Berry("Occa Berry", None, 0)
        )
        # Cheek Pouch heals on eating any berry; Harvest regrows any berry
        self.assertEqual(
            berry(mon(item="Occa Berry", ability="Cheek Pouch"), HP).heal, 53
        )
        self.assertEqual(
            berry(mon(item="Chilan Berry", ability="Harvest"), HP).regrow,
            Fraction(1, 2),
        )

    def test_klutz_and_unnerve_stop_the_berry(self):
        self.assertIsNone(berry(mon(item="Sitrus Berry", ability="Klutz"), HP))
        self.assertIsNone(berry(mon(item="Sitrus Berry", unnerved=True), HP))


if __name__ == "__main__":
    unittest.main()
