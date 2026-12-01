"""End-to-end regression tests: run each command on a fixed config and compare
its console output and sweep log to tests/golden/.

Regenerate after an intentional output change with:
    UPDATE_GOLDEN=1 python3 -m unittest discover tests
"""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

import spread
from optimiser import ROOT, report
from optimiser.config import load
from optimiser.errors import ConfigError

GOLDEN = Path(__file__).resolve().parent / "golden"
LOG = ROOT / "outputs" / "tests" / "outputs.txt"


def attacker(name, nature, item, ability, stat, move, **extra):
    return {
        "name": name,
        "nature": nature,
        "item": item,
        "ability": ability,
        "sp": {stat: 32},
        "move": move,
        **extra,
    }


def set_text(*lines):
    return "\n".join(lines) + "\n"


KINGAMBIT = attacker(
    "Kingambit", "Adamant", "Black Glasses", "Supreme Overlord", "atk", "Kowtow Cleave"
)
RILLABOOM = attacker(
    "Rillaboom", "Adamant", "Miracle Seed", None, "atk", "Grassy Glide"
)
URSHIFU = attacker(
    "Urshifu-Rapid-Strike", "Adamant", "Choice Band", "Unseen Fist", "atk", "Aqua Jet"
)
FLUTTER = attacker("Flutter Mane", "Modest", "Life Orb", None, "spa", "Dazzling Gleam")

# one attacker into Garchomp
SINGLE = {
    "DEFENDER_NAME": "Garchomp",
    "DEFENDER_NATURE": "Impish",
    "DEFENDER_ABILITY": "Rough Skin",
    "BUDGET": 32,
    "ATTACKERS": [KINGAMBIT],
}
WOOD_HAMMER = {**RILLABOOM, "move": "Wood Hammer"}

# two attackers into Incineroar
MULTI = {
    "DEFENDER_NAME": "Incineroar",
    "DEFENDER_NATURE": "Careful",
    "DEFENDER_ITEM": "Sitrus Berry",
    "DEFENDER_ABILITY": "Intimidate",
    "BUDGET": 32,
    "ATTACKERS": [URSHIFU, FLUTTER],
    "GAME_TYPE": "Doubles",
}

URSHIFU_SET = set_text(
    "Urshifu-Rapid-Strike @ Choice Band",
    "Ability: Unseen Fist",
    "SPs: 32 Atk / 32 Spe",
    "Jolly Nature",
)
FLUTTER_SET = set_text(
    "Flutter Mane @ Booster Energy",
    "Ability: Protosynthesis",
    "SPs: 2 HP / 32 SpA / 32 Spe",
    "Timid Nature",
)
KINGAMBIT_SET = set_text(
    "Kingambit @ Black Glasses",
    "Ability: Supreme Overlord",
    "SPs: 32 Atk / 32 Spe",
    "Adamant Nature",
)

BUILD = {
    "POKEMON": set_text("Garchomp @ Clear Amulet", "Ability: Rough Skin"),
    "GOALS": [
        {"outspeed": URSHIFU_SET},
        {"ko": FLUTTER_SET, "move": "Iron Head"},
        {"survive": KINGAMBIT_SET, "move": "Kowtow Cleave"},
    ],
    "GAME_TYPE": "Doubles",
}

# case name -> (command, config)
CASES = {
    "single_def_tolerance": (
        "optimise",
        {**SINGLE, "TUNER": {"priority": "hp", "tolerance": 0.5}},
    ),
    "single_spd_auto": (
        "optimise",
        {
            **SINGLE,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [
                attacker(
                    "Flutter Mane",
                    "Modest",
                    "Choice Specs",
                    "Protosynthesis",
                    "spa",
                    "Dazzling Gleam",
                )
            ],
            "TUNER": {"priority": "spd"},
        },
    ),
    "single_existing_cap": (
        "optimise",
        {
            **SINGLE,
            "DEFENDER_SP": {"hp": 20, "def": 20},
            "WEATHER": "Sand",
            "IS_REFLECT": True,
        },
    ),
    "single_survive_rolls": (
        "survive",
        {**SINGLE, "ATTACKERS": [{**KINGAMBIT, "boost": 2}], "SURVIVE_ROLLS": 14},
    ),
    "single_tuner_rolls": (
        "optimise",
        {
            **SINGLE,
            "ATTACKERS": [{**KINGAMBIT, "boost": 2}],
            "BUDGET": 22,
            "SURVIVE_ROLLS": 8,
            "TUNER": {"priority": "hp"},
        },
    ),
    "single_protosynthesis": (
        # Booster Energy boosts the highest stat; with 32 Atk SP held fixed the
        # boost moves from Atk to Def only once enough Def SP is invested.
        "optimise",
        {
            **SINGLE,
            "DEFENDER_NAME": "Great Tusk",
            "DEFENDER_ITEM": "Booster Energy",
            "DEFENDER_ABILITY": "Protosynthesis",
            "DEFENDER_SP": {"atk": 32, "spe": 2},
            "ATTACKERS": [WOOD_HAMMER],
        },
    ),
    "single_forced_boosted_stat": (
        # no Booster Energy or Sun, but the boost is forced onto Def
        "optimise",
        {
            **SINGLE,
            "DEFENDER_NAME": "Great Tusk",
            "DEFENDER_ABILITY": "Protosynthesis",
            "DEFENDER_BOOSTED_STAT": "def",
            "ATTACKERS": [WOOD_HAMMER],
        },
    ),
    "single_survive_chip": (
        # same matchup as single_survive_auto, after neutral Stealth Rock
        "survive",
        {
            **SINGLE,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [{**KINGAMBIT, "boost": 2}],
            "PRIOR_DAMAGE_PCT": 12.5,
        },
    ),
    "single_showdown_sets": (
        # both mons come entirely from pasted sets; the config's own names are
        # placeholders the sets must override
        "optimise",
        {
            **SINGLE,
            "DEFENDER_NAME": "Pikachu",
            "DEFENDER_SET": (
                "Garchomp @ Rocky Helmet\n"
                "Ability: Rough Skin\n"
                "SPs: 2 HP / 20 Def / 32 Atk / 12 Spe\n"
                "Impish Nature\n"
                "- Earthquake\n"
            ),
            "ATTACKERS": [
                {
                    **KINGAMBIT,
                    "name": "Pikachu",
                    "set": (
                        "Gambit (Kingambit) (M) @ Black Glasses\n"
                        "Ability: Supreme Overlord\n"
                        "EVs: 252 HP / 252 Atk / 4 SpD\n"
                        "Adamant Nature\n"
                        "- Kowtow Cleave\n"
                    ),
                }
            ],
        },
    ),
    "single_aurora_veil": ("optimise", {**SINGLE, "IS_AURORA_VEIL": True}),
    "single_survive_auto": (
        "survive",
        {
            **SINGLE,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [{**KINGAMBIT, "boost": 2}],
        },
    ),
    "single_survive_two_hits_sitrus": (
        "survive",
        {
            **SINGLE,
            "DEFENDER_ITEM": "Sitrus Berry",
            "ATTACKERS": [{**KINGAMBIT, "boost": 1}],
            "HITS": 2,
        },
    ),
    "single_survive_three_hits_harvest": (
        # Harvest regrows the eaten Sitrus Berry half the time at each turn end
        "survive",
        {
            **SINGLE,
            "DEFENDER_NAME": "Tropius",
            "DEFENDER_ITEM": "Sitrus Berry",
            "DEFENDER_ABILITY": "Harvest",
            "HITS": 3,
            "SURVIVE_ROLLS": 8,
        },
    ),
    "single_survive_two_hits_seeded": (
        # Leech Seed drains 1/8 between the two hits
        "survive",
        {**SINGLE, "HITS": 2, "DEFENDER_SEEDED": True},
    ),
    "multi_occa_berry": (
        # Heat Wave eats the Occa Berry, so Flare Blitz hits at full power
        "survive",
        {
            "DEFENDER_NAME": "Kingambit",
            "DEFENDER_NATURE": "Careful",
            "DEFENDER_ITEM": "Occa Berry",
            "ATTACKERS": [
                {
                    "name": "Chi-Yu",
                    "nature": "Modest",
                    "sp": {"spa": 32},
                    "move": "Heat Wave",
                },
                {"name": "Incineroar", "nature": "Adamant", "move": "Flare Blitz"},
            ],
            "GAME_TYPE": "Doubles",
        },
    ),
    "single_survive_knock_off_sitrus": (
        # the first Knock Off takes the Sitrus Berry before it can be eaten;
        # the second is 1x, with nothing left to knock off
        "survive",
        {
            **SINGLE,
            "DEFENDER_ITEM": "Sitrus Berry",
            "ATTACKERS": [{**KINGAMBIT, "move": "Knock Off"}],
            "HITS": 2,
        },
    ),
    "single_two_hits_leftovers": (
        # Garchomp is sand-immune, so only Leftovers applies between hits
        "optimise",
        {
            **SINGLE,
            "DEFENDER_ITEM": "Leftovers",
            "WEATHER": "Sand",
            "HITS": 2,
            "SURVIVE_ROLLS": 12,
            "TUNER": {"priority": "def"},
        },
    ),
    "single_frontier": (
        "frontier",
        {
            **SINGLE,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [{**KINGAMBIT, "boost": 2}],
        },
    ),
    "multi_frontier": (
        "frontier",
        {
            **MULTI,
            "DEFENDER_NATURE": None,
            "COMBINE": "each",
            "ATTACKERS": [{**URSHIFU, "boost": 1}, {**FLUTTER, "boost": 1}],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "build_basic": ("build", BUILD),
    "build_full_budget": (
        # four goals that only just fit: the answer spends all 66 SP
        "build",
        {
            **BUILD,
            "GOALS": [*BUILD["GOALS"], {"survive": FLUTTER_SET, "move": "Moonblast"}],
        },
    ),
    "build_survive_seeded": (
        # surviving two Kowtow Cleaves with Leech Seed draining in between
        "build",
        {
            **BUILD,
            "GOALS": [
                {
                    "survive": KINGAMBIT_SET,
                    "move": "Kowtow Cleave",
                    "hits": 2,
                    "seeded": True,
                },
            ],
        },
    ),
    "build_bulk_two_stats": (
        # survive goals on both Def and SpD; Surging Strikes hits 3 times, so
        # the Sitrus Berry can trigger mid-move
        "build",
        {
            **BUILD,
            "POKEMON": set_text("Incineroar @ Sitrus Berry", "Ability: Intimidate"),
            "GOALS": [
                {
                    "survive": URSHIFU_SET.replace("Choice Band", "Focus Sash"),
                    "move": "Surging Strikes",
                },
                {"survive": FLUTTER_SET, "move": "Moonblast", "rolls": 15},
                {"survive": KINGAMBIT_SET, "move": "Kowtow Cleave", "hits": 2},
            ],
        },
    ),
    "build_impossible": (
        "build",
        {
            **BUILD,
            "POKEMON": set_text("Incineroar @ Sitrus Berry", "Ability: Intimidate"),
            "GOALS": [
                {"survive": URSHIFU_SET, "move": "Surging Strikes"},
                {"survive": FLUTTER_SET, "move": "Moonblast"},
            ],
        },
    ),
    "multi_one_stat": (
        "optimise",
        {**MULTI, "ATTACKERS": [URSHIFU, RILLABOOM], "TUNER": {"priority": "hp"}},
    ),
    "multi_two_stat_auto": (
        "optimise",
        {
            **MULTI,
            "DEFENDER_NATURE": None,
            "TUNER": {"priority": "hp", "tolerance": 1.0},
        },
    ),
    "multi_immune": (
        "optimise",
        {
            **MULTI,
            "DEFENDER_NAME": "Corviknight",
            "DEFENDER_ITEM": "Leftovers",
            "DEFENDER_ABILITY": "Pressure",
            "ATTACKERS": [
                attacker("Garchomp", "Jolly", None, None, "atk", "Earthquake"),
                URSHIFU,
            ],
        },
    ),
    "multi_body_press": (
        "optimise",
        {
            **MULTI,
            "ATTACKERS": [
                attacker(
                    "Corviknight",
                    "Impish",
                    None,
                    "Mirror Armor",
                    "def",
                    "Body Press",
                    boost=1,
                ),
                RILLABOOM,
            ],
        },
    ),
    "multi_quark_drive": (
        "optimise",
        {
            **MULTI,
            "TERRAIN": "Electric",
            "ATTACKERS": [
                attacker(
                    "Iron Hands", "Adamant", None, "Quark Drive", "atk", "Drain Punch"
                ),
                FLUTTER,
            ],
        },
    ),
    "multi_showdown_sets": (
        "optimise",
        {
            **MULTI,
            "DEFENDER_NAME": "Pikachu",
            "DEFENDER_SET": (
                "Incineroar @ Safety Goggles\n"
                "Ability: Intimidate\n"
                "SPs: 32 HP / 4 Atk / 2 Spe\n"
                "Careful Nature\n"
            ),
            "ATTACKERS": [
                {
                    **URSHIFU,
                    "name": "Pikachu",
                    "set": (
                        "Urshifu-Rapid-Strike @ Mystic Water\n"
                        "Ability: Unseen Fist\n"
                        "SPs: 32 Atk / 32 Spe / 2 HP\n"
                        "Jolly Nature\n"
                    ),
                },
                FLUTTER,
            ],
        },
    ),
    "multi_survive_rolls": (
        "survive",
        {
            **MULTI,
            "ATTACKERS": [{**URSHIFU, "item": None}, FLUTTER],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "multi_each": (
        "optimise",
        {
            **MULTI,
            "DEFENDER_NATURE": None,
            "COMBINE": "each",
            "TUNER": {"priority": "hp", "tolerance": 1.0},
        },
    ),
    "multi_each_survive": (
        "survive",
        {
            **MULTI,
            "COMBINE": "each",
            "ATTACKERS": [{**URSHIFU, "boost": 1}, {**FLUTTER, "boost": 1}],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "multi_survive_auto": (
        "survive",
        {
            **MULTI,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [{**URSHIFU, "item": None}, FLUTTER],
        },
    ),
}


def run_case(command, cfg) -> tuple[str, str]:
    """(stdout, sweep log) from running `command` on `cfg`."""
    LOG.unlink(missing_ok=True)
    out = io.StringIO()
    with mock.patch.object(report, "LOG_FILE", LOG), redirect_stdout(out):
        spread.run(command, cfg)
    return out.getvalue(), LOG.read_text() if LOG.exists() else ""


class GoldenTest(unittest.TestCase):
    maxDiff = None


def _make_test(name, command, cfg):
    def test(self):
        stdout, sweep_log = run_case(command, cfg)
        for suffix, actual in {"stdout": stdout, "log": sweep_log}.items():
            path = GOLDEN / f"{name}.{suffix}"
            if os.environ.get("UPDATE_GOLDEN"):
                path.write_text(actual)
            else:
                self.assertEqual(actual, path.read_text(), f"{name}.{suffix}")

    return test


for _name, (_command, _cfg) in CASES.items():
    setattr(GoldenTest, f"test_{_name}", _make_test(_name, _command, _cfg))


class ValidationTest(unittest.TestCase):
    def assert_rejected(self, command, cfg, message):
        with self.assertRaises(ConfigError) as caught:
            run_case(command, cfg)
        self.assertIn(message, str(caught.exception))

    def test_bad_weather(self):
        for base in (SINGLE, MULTI):
            self.assert_rejected("optimise", {**base, "WEATHER": "Hail"}, "WEATHER")

    def test_bad_game_type_suggests_the_right_case(self):
        self.assert_rejected(
            "optimise", {**SINGLE, "GAME_TYPE": "doubles"}, "did you mean 'Doubles'?"
        )

    def test_nature_typo(self):
        self.assert_rejected(
            "optimise",
            {**SINGLE, "DEFENDER_NATURE": "Bolt"},
            "DEFENDER_NATURE 'Bolt' isn't a nature -- did you mean 'Bold'?",
        )

    def test_unknown_species_and_move(self):
        self.assert_rejected(
            "optimise",
            {**SINGLE, "DEFENDER_NAME": "Garchmop"},
            "defender: unknown Pokémon 'Garchmop' -- did you mean 'Garchomp'?",
        )
        self.assert_rejected(
            "survive",
            {**MULTI, "ATTACKERS": [URSHIFU, {**FLUTTER, "move": "Moonblst"}]},
            "attacker 2: unknown move 'Moonblst' -- did you mean 'Moonblast'?",
        )

    def test_old_and_misspelt_settings(self):
        self.assert_rejected(
            "optimise", {**SINGLE, "EXISTING_HP_SP": 4}, "is now part of DEFENDER_SP"
        )
        self.assert_rejected(
            "optimise",
            {**SINGLE, "DEFENDR_ITEM": "Leftovers"},
            "unknown setting DEFENDR_ITEM -- did you mean 'DEFENDER_ITEM'?",
        )
        self.assert_rejected(
            "optimise",
            {**SINGLE, "ATTACKERS": [{**KINGAMBIT, "abilty": "Defiant"}]},
            "attacker 1: unknown key 'abilty' -- did you mean 'ability'?",
        )

    def test_unfilled_value(self):
        self.assert_rejected(
            "optimise",
            {**SINGLE, "DEFENDER_ITEM": ...},
            "DEFENDER_ITEM isn't filled in",
        )

    def test_boosted_stat_needs_proto_or_quark(self):
        self.assert_rejected(
            "optimise",
            {**SINGLE, "DEFENDER_BOOSTED_STAT": "def"},
            "only Protosynthesis and Quark Drive",
        )

    def test_prior_damage_range(self):
        self.assert_rejected(
            "optimise", {**MULTI, "PRIOR_DAMAGE_PCT": 100}, "PRIOR_DAMAGE_PCT"
        )

    def test_bad_combine(self):
        self.assert_rejected("optimise", {**MULTI, "COMBINE": "both"}, "COMBINE")

    def test_tuner_priority_must_be_hit(self):
        self.assert_rejected(
            "optimise",
            {**SINGLE, "TUNER": {"priority": "spd"}},
            "TUNER's 'priority' must be one of 'hp', 'def'",
        )

    def test_build_goal_needs_one_kind(self):
        self.assert_rejected(
            "build",
            {**BUILD, "GOALS": [{"move": "Iron Head"}]},
            "goal 1 needs exactly one of",
        )

    def test_grass_types_cannot_be_seeded(self):
        self.assert_rejected(
            "survive",
            {**SINGLE, "DEFENDER_NAME": "Rillaboom", "DEFENDER_SEEDED": True},
            "Grass types can't be seeded",
        )
        grass_goal = {"ko": set_text("Rillaboom"), "move": "Iron Head", "seeded": True}
        self.assert_rejected(
            "build",
            {**BUILD, "GOALS": [grass_goal]},
            "the target is a Grass type and can't be seeded",
        )

    def test_build_goal_hits_must_be_a_number(self):
        goal = {"survive": URSHIFU_SET, "move": "Surging Strikes", "hits": True}
        self.assert_rejected(
            "build",
            {**BUILD, "GOALS": [goal]},
            "goal 1's 'hits' must be a whole number from 1 to 10, not True",
        )

    def test_build_goal_unknown_key(self):
        self.assert_rejected(
            "build",
            {**BUILD, "GOALS": [{"outspeed": URSHIFU_SET, "rolls": 15}]},
            "unknown keys ['rolls']",
        )

    def test_helper_constants_are_allowed(self):
        stdout, _ = run_case("build", {**BUILD, "URSHIFU": URSHIFU_SET})
        self.assertIn("BEST SPREAD", stdout)


class ColourTest(unittest.TestCase):
    def test_colour_only_in_a_terminal(self):
        # FORCE_COLOR stands in for a terminal; the goldens cover piped output
        with mock.patch.dict(os.environ, {"FORCE_COLOR": "1"}):
            out = io.StringIO()
            with redirect_stdout(out):
                report.mechanics_note(["Flutter Mane"])
        self.assertIn("\x1b[", out.getvalue())
        self.assertIn("Flutter Mane", out.getvalue())


class KoColourTest(unittest.TestCase):
    def test_calc_colour_follows_the_ko_verdict(self):
        def style(verdict):
            return report._ko_style(
                f"Kingambit Sucker Punch vs. Latias: 1-2 (1 - 2%){verdict}"
            )

        self.assertEqual(style(" -- guaranteed OHKO"), report.BAD)
        self.assertEqual(style(" -- 43.8% chance to OHKO"), report.SOME)
        self.assertEqual(style(" -- guaranteed 2HKO"), report.GOOD)
        self.assertEqual(style(" -- 13.3% chance to 2HKO"), report.GOOD)
        self.assertEqual(style(""), report.GOOD)  # immune: no verdict


class ConfigFileTest(unittest.TestCase):
    def write(self, directory, text):
        path = Path(directory) / "defend.py"
        path.write_text(text)
        return path

    def test_syntax_error_names_the_line(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, 'DEFENDER_NAME = "Garchomp"\nBUDGET = = 3\n')
            with self.assertRaisesRegex(ConfigError, "line 2: invalid syntax"):
                load(path)

    def test_unquoted_text_hint(self):
        with tempfile.TemporaryDirectory() as d:
            path = self.write(d, "DEFENDER_NATURE = Bold\n")
            with self.assertRaises(ConfigError) as caught:
                load(path)
            self.assertIn("line 1: NameError", str(caught.exception))
            self.assertIn("quotes", caught.exception.hint)

    def test_main_reports_errors_without_a_traceback(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, "DEFENDER_NATURE = Bold\n")
            err = io.StringIO()
            with redirect_stderr(err):
                code = spread.main(["optimise"], config_dir=Path(d))
        self.assertEqual(code, 1)
        self.assertIn("error:", err.getvalue())
        self.assertNotIn("Traceback", err.getvalue())

    def test_main_creates_a_missing_config_from_the_template(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "defend.example.py").write_text("BUDGET = 1\n")
            with redirect_stdout(io.StringIO()):
                code = spread.main(["survive"], config_dir=Path(d))
            self.assertEqual(code, 0)
            self.assertEqual((Path(d) / "defend.py").read_text(), "BUDGET = 1\n")


if __name__ == "__main__":
    unittest.main()
