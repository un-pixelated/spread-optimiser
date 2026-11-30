# End-to-end regression tests: run each entry-point script against a fixed
# config and compare its console output + sweep log to tests/golden/.
# Regenerate after an intentional output change with:
#   UPDATE_GOLDEN=1 python3 -m unittest discover tests

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = Path(__file__).resolve().parent / "golden"
OUTPUTS = "outputs/tests"  # relative to ROOT, gitignored

SINGLE_BASE = {
    "DEFENDER_NAME": "Garchomp",
    "DEFENDER_NATURE": "Impish",
    "DEFENDER_ITEM": None,
    "DEFENDER_ABILITY": "Rough Skin",
    "DEFENDER_ABILITY_ON": False,
    "DEFENDER_BOOSTED_STAT": None,
    "DEFENDER_STATUS": None,
    "DEFENSIVE_STAT": "def",
    "DEFENDER_BOOST": 0,
    "EXISTING_HP_SP": 0,
    "EXISTING_DEF_SP": 0,
    "DEFENDER_OTHER_SP": {},
    "BUDGET": 32,
    "ATTACKER_NAME": "Kingambit",
    "ATTACKER_NATURE": "Adamant",
    "ATTACKER_ITEM": "Black Glasses",
    "ATTACKER_ABILITY": "Supreme Overlord",
    "ATTACKER_ABILITY_ON": False,
    "ATTACKER_BOOSTED_STAT": None,
    "ATTACKER_STATUS": None,
    "ATTACKER_SP": {"atk": 32},
    "ATTACKING_STAT": "atk",
    "ATTACKER_BOOST": 0,
    "MOVE_NAME": "Kowtow Cleave",
    "MOVE_IS_CRIT": False,
    "ATTACKER_SET": None,
    "DEFENDER_SET": None,
    "GAME_TYPE": "Singles",
    "WEATHER": None,
    "TERRAIN": None,
    "IS_REFLECT": False,
    "IS_LIGHT_SCREEN": False,
    "IS_AURORA_VEIL": False,
    "IS_HELPING_HAND": False,
    "IS_FRIEND_GUARD": False,
    "TUNER": None,
    "SURVIVE_ROLLS": 16,
    "HITS": 1,
    "PRIOR_DAMAGE_PCT": 0,
}

FLUTTER_MANE = {
    "ATTACKER_NAME": "Flutter Mane",
    "ATTACKER_NATURE": "Modest",
    "ATTACKER_ITEM": "Choice Specs",
    "ATTACKER_ABILITY": "Protosynthesis",
    "ATTACKER_SP": {"spa": 32},
    "ATTACKING_STAT": "spa",
    "MOVE_NAME": "Dazzling Gleam",
    "DEFENSIVE_STAT": "spd",
}


def attacker(name, nature, item, ability, stat, move, def_stat, **extra):
    return {
        "name": name,
        "set": None,
        "nature": nature,
        "item": item,
        "ability": ability,
        "ability_on": False,
        "boosted_stat": None,
        "status": None,
        "sp": {stat: 32},
        "attacking_stat": stat,
        "boost": 0,
        "move_name": move,
        "move_is_crit": False,
        "defensive_stat": def_stat,
        "defender_boost": 0,
        **extra,
    }


URSHIFU = attacker(
    "Urshifu-Rapid-Strike",
    "Adamant",
    "Choice Band",
    "Unseen Fist",
    "atk",
    "Aqua Jet",
    "def",
)
RILLABOOM = attacker(
    "Rillaboom", "Adamant", "Miracle Seed", None, "atk", "Grassy Glide", "def"
)
FLUTTER = attacker(
    "Flutter Mane", "Modest", "Life Orb", None, "spa", "Dazzling Gleam", "spd"
)

MULTI_BASE = {
    "DEFENDER_NAME": "Incineroar",
    "DEFENDER_NATURE": "Careful",
    "DEFENDER_ITEM": "Sitrus Berry",
    "DEFENDER_ABILITY": "Intimidate",
    "DEFENDER_ABILITY_ON": False,
    "DEFENDER_BOOSTED_STAT": None,
    "DEFENDER_STATUS": None,
    "EXISTING_HP_SP": 0,
    "EXISTING_DEF_SP": 0,
    "EXISTING_SPD_SP": 0,
    "DEFENDER_OTHER_SP": {},
    "DEFENDER_SET": None,
    "BUDGET": 32,
    "ATTACKERS": [URSHIFU, FLUTTER],
    "GAME_TYPE": "Doubles",
    "WEATHER": None,
    "TERRAIN": None,
    "IS_REFLECT": False,
    "IS_LIGHT_SCREEN": False,
    "IS_AURORA_VEIL": False,
    "IS_HELPING_HAND": False,
    "IS_FRIEND_GUARD": False,
    "TUNER": None,
    "COMBINE": "sum",
    "SURVIVE_ROLLS": 16,
    "HITS": 1,
    "PRIOR_DAMAGE_PCT": 0,
}


def set_text(*lines):
    return "\n".join(lines) + "\n"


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

BUILD_BASE = {
    "POKEMON": set_text("Garchomp @ Clear Amulet", "Ability: Rough Skin"),
    "GOALS": [
        {"outspeed": URSHIFU_SET},
        {"ko": FLUTTER_SET, "move": "Iron Head"},
        {"survive": KINGAMBIT_SET, "move": "Kowtow Cleave"},
    ],
    "GAME_TYPE": "Doubles",
    "WEATHER": None,
    "TERRAIN": None,
}

# case name -> (script, config)
CASES = {
    "single_def_tolerance": (
        "calc/single/calc.py",
        {**SINGLE_BASE, "TUNER": {"priority": "hp", "tolerance": 0.5}},
    ),
    "single_spd_auto": (
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            **FLUTTER_MANE,
            "DEFENDER_NATURE": None,
            "TUNER": {"priority": "spd"},
        },
    ),
    "single_existing_cap": (
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "EXISTING_HP_SP": 20,
            "EXISTING_DEF_SP": 20,
            "WEATHER": "Sand",
            "IS_REFLECT": True,
        },
    ),
    "single_survive_rolls": (
        "calc/single/survive.py",
        {**SINGLE_BASE, "ATTACKER_BOOST": 2, "SURVIVE_ROLLS": 14},
    ),
    "single_tuner_rolls": (
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "ATTACKER_BOOST": 2,
            "BUDGET": 22,
            "SURVIVE_ROLLS": 8,
            "TUNER": {"priority": "hp"},
        },
    ),
    "single_protosynthesis": (
        # Booster Energy boosts the highest stat; with 32 Atk SP held fixed the
        # boost moves from Atk to Def only once enough Def SP is invested.
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "DEFENDER_NAME": "Great Tusk",
            "DEFENDER_ITEM": "Booster Energy",
            "DEFENDER_ABILITY": "Protosynthesis",
            "DEFENDER_OTHER_SP": {"atk": 32, "spe": 2},
            "ATTACKER_NAME": "Rillaboom",
            "ATTACKER_ITEM": "Miracle Seed",
            "ATTACKER_ABILITY": None,
            "MOVE_NAME": "Wood Hammer",
        },
    ),
    "single_forced_boosted_stat": (
        # no Booster Energy or Sun, but the boost is forced onto Def
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "DEFENDER_NAME": "Great Tusk",
            "DEFENDER_ABILITY": "Protosynthesis",
            "DEFENDER_BOOSTED_STAT": "def",
            "ATTACKER_NAME": "Rillaboom",
            "ATTACKER_ITEM": "Miracle Seed",
            "ATTACKER_ABILITY": None,
            "MOVE_NAME": "Wood Hammer",
        },
    ),
    "single_survive_chip": (
        # same matchup as single_survive_auto, after neutral Stealth Rock
        "calc/single/survive.py",
        {
            **SINGLE_BASE,
            "DEFENDER_NATURE": None,
            "ATTACKER_BOOST": 2,
            "PRIOR_DAMAGE_PCT": 12.5,
        },
    ),
    "single_showdown_sets": (
        # both mons come entirely from pasted sets; the config's own names are
        # placeholders the sets must override
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "DEFENDER_NAME": "Pikachu",
            "ATTACKER_NAME": "Pikachu",
            "DEFENDER_SET": (
                "Garchomp @ Rocky Helmet\n"
                "Ability: Rough Skin\n"
                "SPs: 2 HP / 20 Def / 32 Atk / 12 Spe\n"
                "Impish Nature\n"
                "- Earthquake\n"
            ),
            "ATTACKER_SET": (
                "Gambit (Kingambit) (M) @ Black Glasses\n"
                "Ability: Supreme Overlord\n"
                "EVs: 252 HP / 252 Atk / 4 SpD\n"
                "Adamant Nature\n"
                "- Kowtow Cleave\n"
            ),
        },
    ),
    "single_aurora_veil": (
        "calc/single/calc.py",
        {**SINGLE_BASE, "IS_AURORA_VEIL": True},
    ),
    "single_survive_auto": (
        "calc/single/survive.py",
        {**SINGLE_BASE, "DEFENDER_NATURE": None, "ATTACKER_BOOST": 2},
    ),
    "single_survive_two_hits_sitrus": (
        "calc/single/survive.py",
        {
            **SINGLE_BASE,
            "DEFENDER_ITEM": "Sitrus Berry",
            "ATTACKER_BOOST": 1,
            "HITS": 2,
        },
    ),
    "single_two_hits_leftovers": (
        # Garchomp is sand-immune, so only Leftovers applies between hits
        "calc/single/calc.py",
        {
            **SINGLE_BASE,
            "DEFENDER_ITEM": "Leftovers",
            "WEATHER": "Sand",
            "HITS": 2,
            "SURVIVE_ROLLS": 12,
            "TUNER": {"priority": "def"},
        },
    ),
    "single_frontier": (
        "calc/single/frontier.py",
        {**SINGLE_BASE, "DEFENDER_NATURE": None, "ATTACKER_BOOST": 2},
    ),
    "multi_frontier": (
        "calc/multi/frontier.py",
        {
            **MULTI_BASE,
            "DEFENDER_NATURE": None,
            "COMBINE": "each",
            "ATTACKERS": [{**URSHIFU, "boost": 1}, {**FLUTTER, "boost": 1}],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "build_basic": ("calc/build/build.py", BUILD_BASE),
    "build_full_budget": (
        # four goals that only just fit: the answer spends all 66 SP
        "calc/build/build.py",
        {
            **BUILD_BASE,
            "GOALS": [
                *BUILD_BASE["GOALS"],
                {"survive": FLUTTER_SET, "move": "Moonblast"},
            ],
        },
    ),
    "build_bulk_two_stats": (
        # survive goals on both Def and SpD; Surging Strikes hits 3 times, so
        # the Sitrus Berry can trigger mid-move
        "calc/build/build.py",
        {
            **BUILD_BASE,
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
        "calc/build/build.py",
        {
            **BUILD_BASE,
            "POKEMON": set_text("Incineroar @ Sitrus Berry", "Ability: Intimidate"),
            "GOALS": [
                {"survive": URSHIFU_SET, "move": "Surging Strikes"},
                {"survive": FLUTTER_SET, "move": "Moonblast"},
            ],
        },
    ),
    "multi_one_stat": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "ATTACKERS": [URSHIFU, RILLABOOM],
            "TUNER": {"priority": "hp"},
        },
    ),
    "multi_two_stat_auto": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "DEFENDER_NATURE": None,
            "TUNER": {"priority": "hp", "tolerance": 1.0},
        },
    ),
    "multi_immune": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "DEFENDER_NAME": "Corviknight",
            "DEFENDER_ITEM": "Leftovers",
            "DEFENDER_ABILITY": "Pressure",
            "ATTACKERS": [
                attacker("Garchomp", "Jolly", None, None, "atk", "Earthquake", "def"),
                URSHIFU,
            ],
        },
    ),
    "multi_body_press": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "ATTACKERS": [
                {
                    **attacker(
                        "Corviknight",
                        "Impish",
                        None,
                        "Mirror Armor",
                        "def",
                        "Body Press",
                        "def",
                    ),
                    "boost": 1,
                },
                RILLABOOM,
            ],
        },
    ),
    "multi_quark_drive": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "TERRAIN": "Electric",
            "ATTACKERS": [
                attacker(
                    "Iron Hands",
                    "Adamant",
                    None,
                    "Quark Drive",
                    "atk",
                    "Drain Punch",
                    "def",
                ),
                FLUTTER,
            ],
        },
    ),
    "multi_showdown_sets": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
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
        "calc/multi/survive.py",
        {
            **MULTI_BASE,
            "ATTACKERS": [{**URSHIFU, "item": None}, FLUTTER],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "multi_each": (
        "calc/multi/calc.py",
        {
            **MULTI_BASE,
            "DEFENDER_NATURE": None,
            "COMBINE": "each",
            "TUNER": {"priority": "hp", "tolerance": 1.0},
        },
    ),
    "multi_each_survive": (
        "calc/multi/survive.py",
        {
            **MULTI_BASE,
            "COMBINE": "each",
            "ATTACKERS": [{**URSHIFU, "boost": 1}, {**FLUTTER, "boost": 1}],
            "SURVIVE_ROLLS": 14,
        },
    ),
    "multi_survive_auto": (
        "calc/multi/survive.py",
        {
            **MULTI_BASE,
            "DEFENDER_NATURE": None,
            "ATTACKERS": [{**URSHIFU, "item": None}, FLUTTER],
        },
    ),
}


def write_config(directory, values):
    lines = [f"{key} = {value!r}" for key, value in values.items()]
    (Path(directory) / "config.py").write_text("\n".join(lines) + "\n")


def run_case(script, values):
    """Returns (stdout, sweep_log_text or None, returncode, stderr)."""
    log = ROOT / OUTPUTS / "outputs.txt"
    if log.exists():
        log.unlink()
    with tempfile.TemporaryDirectory() as fixture:
        write_config(fixture, values)
        proc = subprocess.run(
            [
                sys.executable,
                str(ROOT / "tests" / "_run.py"),
                fixture,
                str(ROOT / script),
            ],
            capture_output=True,
            text=True,
            env={**os.environ, "SPREAD_OPTIMISER_OUTPUTS": OUTPUTS},
        )
    return (
        proc.stdout,
        log.read_text() if log.exists() else None,
        proc.returncode,
        proc.stderr,
    )


class GoldenTest(unittest.TestCase):
    maxDiff = None

    def assert_golden(self, name, script, values):
        stdout, sweep_log, code, stderr = run_case(script, values)
        self.assertEqual(code, 0, stderr)
        expected = {"stdout": stdout, "log": sweep_log or ""}
        for suffix, actual in expected.items():
            path = GOLDEN / f"{name}.{suffix}"
            if os.environ.get("UPDATE_GOLDEN"):
                GOLDEN.mkdir(exist_ok=True)
                path.write_text(actual)
            else:
                self.assertEqual(actual, path.read_text(), f"{name}.{suffix}")


class ValidationTest(unittest.TestCase):
    def assert_rejected(self, script, values, message):
        stdout, _, code, stderr = run_case(script, values)
        self.assertNotEqual(code, 0)
        self.assertIn(message, stderr)

    def test_bad_weather(self):
        for script, base in [
            ("calc/single/calc.py", SINGLE_BASE),
            ("calc/multi/calc.py", MULTI_BASE),
        ]:
            self.assert_rejected(script, {**base, "WEATHER": "Hail"}, "config.WEATHER")

    def test_bad_game_type(self):
        self.assert_rejected(
            "calc/single/calc.py",
            {**SINGLE_BASE, "GAME_TYPE": "doubles"},
            "config.GAME_TYPE",
        )

    def test_boosted_stat_needs_proto_or_quark(self):
        self.assert_rejected(
            "calc/single/calc.py",
            {**SINGLE_BASE, "DEFENDER_BOOSTED_STAT": "def"},
            "only Protosynthesis and Quark Drive",
        )

    def test_prior_damage_range(self):
        self.assert_rejected(
            "calc/multi/calc.py",
            {**MULTI_BASE, "PRIOR_DAMAGE_PCT": 100},
            "config.PRIOR_DAMAGE_PCT",
        )

    def test_bad_combine(self):
        self.assert_rejected(
            "calc/multi/calc.py",
            {**MULTI_BASE, "COMBINE": "both"},
            "config.COMBINE",
        )

    def test_build_goal_needs_one_kind(self):
        self.assert_rejected(
            "calc/build/build.py",
            {**BUILD_BASE, "GOALS": [{"move": "Iron Head"}]},
            "config.GOALS[0] needs exactly one of",
        )

    def test_build_goal_unknown_key(self):
        self.assert_rejected(
            "calc/build/build.py",
            {**BUILD_BASE, "GOALS": [{"outspeed": URSHIFU_SET, "rolls": 15}]},
            "unknown keys ['rolls']",
        )

    def test_single_tuner_priority_must_be_tracked(self):
        self.assert_rejected(
            "calc/single/calc.py",
            {**SINGLE_BASE, "TUNER": {"priority": "spd"}},
            "config.TUNER['priority']",
        )


def _make_test(name, script, values):
    def test(self):
        self.assert_golden(name, script, values)

    return test


for _name, (_script, _values) in CASES.items():
    setattr(GoldenTest, f"test_{_name}", _make_test(_name, _script, _values))


if __name__ == "__main__":
    unittest.main()
