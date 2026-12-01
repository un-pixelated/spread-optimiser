"""Load a config file and validate it into a Job the defensive search can run.

Every check raises ConfigError with a message naming the setting, so a typo
never surfaces as a stack trace from deep inside a sweep.
"""

import runpy
import traceback
from dataclasses import dataclass
from pathlib import Path

from .bridge import calc_damage, calc_speed, use_mechanics
from .effects import RESIST_BERRIES
from .errors import CalcError, ConfigError, did_you_mean, require
from .rules import (
    GAME_TYPES,
    NATURES,
    PER_STAT_CAP,
    STATS,
    STATUSES,
    TERRAINS,
    TOTAL_CAP,
    WEATHERS,
    max_total,
)
from .sets import set_overrides

FIELD_SETTINGS = {"GAME_TYPE": "Singles", "WEATHER": None, "TERRAIN": None}
SIDE_SETTINGS = {
    "IS_REFLECT": False,
    "IS_LIGHT_SCREEN": False,
    "IS_AURORA_VEIL": False,
    "IS_HELPING_HAND": False,
    "IS_FRIEND_GUARD": False,
}

DEFEND_SETTINGS = {
    "DEFENDER_NAME": None,
    "DEFENDER_NATURE": None,
    "DEFENDER_ITEM": None,
    "DEFENDER_ABILITY": None,
    "DEFENDER_ABILITY_ON": False,
    "DEFENDER_BOOSTED_STAT": None,
    "DEFENDER_STATUS": None,
    "DEFENDER_SP": {},
    "DEFENDER_SET": None,
    "BUDGET": TOTAL_CAP,
    "ATTACKERS": None,
    "COMBINE": "sum",
    **FIELD_SETTINGS,
    **SIDE_SETTINGS,
    "PRIOR_DAMAGE_PCT": 0,
    "DEFENDER_SEEDED": False,
    "HITS": 1,
    "SURVIVE_ROLLS": 16,
    "TUNER": None,
}

BUILD_SETTINGS = {"POKEMON": None, "GOALS": None, **FIELD_SETTINGS}

# The fields a defender and an attacker share.
_MON_KEYS = (
    "name",
    "nature",
    "item",
    "ability",
    "ability_on",
    "boosted_stat",
    "status",
    "sp",
)


ATTACKER_KEYS = {
    "name": None,
    "move": None,
    "set": None,
    "nature": "Serious",
    "item": None,
    "ability": None,
    "ability_on": False,
    "boosted_stat": None,
    "status": None,
    "sp": {},
    "boost": 0,
    "crit": False,
    "defender_boost": 0,
}

# Settings from older versions of this tool, and where each one went.
_SP_MOVED = 'is now part of DEFENDER_SP, e.g. DEFENDER_SP = {"hp": 4, "def": 12}'
_DETECTED = "is no longer needed: the stats each move uses and hits are detected"
_ATTACKER = 'moved into ATTACKERS = [{"name": ..., "move": ..., ...}]'
RENAMED = {
    "EXISTING_HP_SP": _SP_MOVED,
    "EXISTING_DEF_SP": _SP_MOVED,
    "EXISTING_SPD_SP": _SP_MOVED,
    "DEFENDER_OTHER_SP": _SP_MOVED,
    "DEFENSIVE_STAT": _DETECTED,
    "ATTACKING_STAT": _DETECTED,
    "DEFENDER_BOOST": 'moved onto each attacker as "defender_boost"',
    "MOVE_NAME": _ATTACKER,
    "MOVE_IS_CRIT": _ATTACKER,
    **{f"ATTACKER_{key.upper()}": _ATTACKER for key in (*_MON_KEYS, "boost", "set")},
    "move_name": 'is now "move"',
    "move_is_crit": 'is now "crit"',
    "attacking_stat": _DETECTED,
    "defensive_stat": _DETECTED,
}


@dataclass
class Attacker:
    pokemon: dict  # bridge payload, boost already on the stat the move uses
    move: dict
    defensive_stat: str  # the defender stat the move hits: "def" or "spd"
    defender_boost: int  # the defender's boost on that stat


@dataclass
class Job:
    defender: dict  # bridge payload, minus the nature / SP / boosts being tried
    nature: str | None  # None: auto-pick from Bold / Calm / Serious
    attackers: list[Attacker]
    existing: dict  # SP already in HP and in each stat the moves hit
    fixed_sp: dict  # SP in every other stat, left as they are
    budget: int
    field: dict
    combine: str
    hits: int
    survive_rolls: int
    prior_damage_pct: float
    seeded: bool  # Leech Seed drains the defender at each turn end
    track_item: bool  # calc each hit without the item too (it can be lost)
    tuner: dict | None

    @property
    def stats(self) -> list[str]:
        """The defensive stats being searched besides HP: def and/or spd."""
        return [stat for stat in self.existing if stat != "hp"]

    @property
    def fixed(self) -> int:
        return sum(self.fixed_sp.values())

    @property
    def max_total(self) -> int:
        return max_total(self.existing, self.fixed)


def load(path: Path) -> dict:
    """The UPPERCASE names a config file defines."""
    try:
        namespace = runpy.run_path(str(path))
    except SyntaxError as e:
        source = f"\n    {e.text.strip()}" if e.text else ""
        raise ConfigError(f"line {e.lineno}: {e.msg}{source}") from None
    except Exception as e:
        frames = traceback.extract_tb(e.__traceback__)
        line = next((f.lineno for f in frames[::-1] if f.filename == str(path)), "?")
        hint = "text values need quotes, e.g. 'Bold'" if type(e) is NameError else None
        raise ConfigError(f"line {line}: {type(e).__name__}: {e}", hint) from None
    return {name: value for name, value in namespace.items() if name.isupper()}


def settings(cfg: dict, defaults: dict) -> dict:
    """`cfg` with defaults filled in. A leftover setting from an older version
    or a near-miss typo of a real one is an error; any other UPPERCASE name is
    taken to be a helper (like a pasted set) and ignored."""
    for name in cfg:
        if name in defaults:
            continue
        if name in RENAMED:
            raise ConfigError(f"{name} {RENAMED[name]}", _see_example(defaults))
        if suggestion := did_you_mean(name, defaults, cutoff=0.8):
            raise ConfigError(f"unknown setting {name}{suggestion}")
    merged = {name: cfg.get(name, default) for name, default in defaults.items()}
    for name, value in merged.items():
        require(value is not ..., f"{name} isn't filled in")
    return merged


def build_field(cfg: dict) -> dict:
    """The bridge's field payload; screens default to off."""
    _one_of(cfg["GAME_TYPE"], GAME_TYPES, "GAME_TYPE")
    _one_of(cfg["WEATHER"], WEATHERS, "WEATHER")
    _one_of(cfg["TERRAIN"], TERRAINS, "TERRAIN")
    side = {name: cfg.get(name, False) for name in SIDE_SETTINGS}
    for name, value in side.items():
        _bool(value, name)
    return {
        "gameType": cfg["GAME_TYPE"],
        "weather": cfg["WEATHER"],
        "terrain": cfg["TERRAIN"],
        "isReflect": side["IS_REFLECT"],
        "isLightScreen": side["IS_LIGHT_SCREEN"],
        "isAuroraVeil": side["IS_AURORA_VEIL"],
        "isHelpingHand": side["IS_HELPING_HAND"],
        "isFriendGuard": side["IS_FRIEND_GUARD"],
    }


def defend_job(cfg: dict) -> Job:
    """Validate a defend config (optimise / survive / frontier) into a Job."""
    cfg = settings(cfg, DEFEND_SETTINGS)
    defender, from_set = _defender(cfg)
    attackers = _attackers(cfg["ATTACKERS"])

    _one_of(cfg["COMBINE"], ("sum", "each"), "COMBINE")
    _int(cfg["BUDGET"], 0, TOTAL_CAP, "BUDGET")
    _int(cfg["HITS"], 1, 10, "HITS")
    _int(cfg["SURVIVE_ROLLS"], 1, 16, "SURVIVE_ROLLS")
    pct = cfg["PRIOR_DAMAGE_PCT"]
    require(
        isinstance(pct, int | float) and not isinstance(pct, bool) and 0 <= pct < 100,
        f"PRIOR_DAMAGE_PCT must be a number from 0 up to (not including) 100, "
        f"not {pct!r}",
    )
    _bool(cfg["DEFENDER_SEEDED"], "DEFENDER_SEEDED")
    field = build_field(cfg)

    choose_mechanics([defender, *attackers], [a["move"] for a in attackers])
    attackers, probes = _probe(defender, attackers, field, cfg["DEFENDER_SEEDED"])
    hit = sorted({a.defensive_stat for a in attackers})
    sp = defender["sp"]
    if from_set:  # a pasted set's HP and hit stats are what's being optimised
        sp = {stat: v for stat, v in sp.items() if stat not in ("hp", *hit)}
    existing = {stat: sp.get(stat, 0) for stat in ("hp", *hit)}
    fixed_sp = {stat: v for stat, v in sp.items() if stat not in existing}
    payload = _payload(defender)
    del payload["nature"], payload["sp"]

    return Job(
        defender=payload,
        nature=defender["nature"],
        attackers=attackers,
        existing=existing,
        fixed_sp=fixed_sp,
        budget=cfg["BUDGET"],
        field=field,
        combine=cfg["COMBINE"],
        hits=cfg["HITS"],
        survive_rolls=cfg["SURVIVE_ROLLS"],
        prior_damage_pct=pct,
        seeded=cfg["DEFENDER_SEEDED"],
        track_item=item_can_be_lost(probes),
        tuner=_tuner(cfg["TUNER"], hit),
    )


def choose_mechanics(mons, moves):
    """Use Champions mechanics unless a Pokémon, item, ability or move in
    `mons` / `moves` is only in Scarlet/Violet; then use SV and say so."""
    names = {
        "species": [m["name"] for m in mons],
        "items": [m["item"] for m in mons if m["item"]],
        "abilities": [m["ability"] for m in mons if m["ability"]],
        "moves": list(moves),
    }
    missing = use_mechanics(names)
    if missing:
        verb = "is" if len(missing) == 1 else "are"
        print(
            f"Note: {', '.join(missing)} {verb}n't in Pokémon Champions -- "
            "using Scarlet/Violet mechanics."
        )


def _defender(cfg) -> tuple[dict, bool]:
    """(defender, whether it came from a pasted set)."""
    mon = {key: cfg[f"DEFENDER_{key.upper()}"] for key in _MON_KEYS}
    from_set = bool(cfg["DEFENDER_SET"])
    if from_set:
        mon.update(set_overrides(cfg["DEFENDER_SET"], where="DEFENDER_SET"))
    _check_mon(mon, lambda key: "DEFENDER_" + key.upper(), allow_auto_nature=True)
    return mon, from_set


def _attackers(raw) -> list[dict]:
    require(
        isinstance(raw, list | tuple) and 1 <= len(raw) <= 4,
        "ATTACKERS must be a list of 1 to 4 attackers",
        hint='e.g. ATTACKERS = [{"name": "Kingambit", "move": "Kowtow Cleave"}]',
    )
    attackers = []
    for i, entry in enumerate(raw, 1):
        where = f"attacker {i}"
        require(
            isinstance(entry, dict),
            f"{where} must be a dict like {{'name': ..., 'move': ...}}",
        )
        for key in entry:
            if key in RENAMED:
                raise ConfigError(f"{where}: {key!r} {RENAMED[key]}")
            require(
                key in ATTACKER_KEYS,
                f"{where}: unknown key {key!r}{did_you_mean(key, ATTACKER_KEYS)}",
            )
        a = {**ATTACKER_KEYS, **entry}
        if a["set"]:
            a.update(set_overrides(a["set"], where=f"{where}'s set"))
        require(a["move"], f"{where} has no 'move'")
        _check_mon(a, lambda key, where=where: f"{where}'s {key}")
        _int(a["boost"], -6, 6, f"{where}'s boost")
        _int(a["defender_boost"], -6, 6, f"{where}'s defender_boost")
        _bool(a["crit"], f"{where}'s crit")
        attackers.append(a)
    return attackers


def _probe(defender, attackers, field, seeded) -> tuple[list[Attacker], list[dict]]:
    """Check every name with the calc and find the stats each move uses and
    hits (Body Press uses Def, Psyshock hits Def, ...). Also returns each
    attacker's probe calc."""
    probe_defender = {**_payload(defender), "nature": defender["nature"] or "Serious"}
    try:
        calc_speed(probe_defender, field)
    except CalcError as e:
        raise ConfigError(f"defender: {e}") from None

    out, probes = [], []
    for i, a in enumerate(attackers, 1):
        pokemon = _payload(a)
        move = {"name": a["move"], "isCrit": a["crit"]}
        try:
            probe = calc_damage(pokemon, probe_defender, move, field)
        except CalcError as e:
            raise ConfigError(f"attacker {i}: {e}") from None
        probes.append(probe)
        pokemon["boosts"] = {probe["offensiveStat"]: a["boost"]}
        out.append(Attacker(pokemon, move, probe["defensiveStat"], a["defender_boost"]))
    require(
        not seeded or "Grass" not in probe["holder"]["types"],
        "DEFENDER_SEEDED is True, but Grass types can't be seeded",
        hint="set DEFENDER_SEEDED = False",
    )
    return out, probes


def item_can_be_lost(probes) -> bool:
    """Whether the defender in these probe calcs needs its hits calculated
    without its item too: a resist berry is eaten by the first hit it
    weakens, and Knock Off removes any item it can."""
    item = probes[0]["holder"]["item"]
    return item in RESIST_BERRIES or any(probe["knocksOff"] for probe in probes)


def _tuner(tuner, hit) -> dict | None:
    if tuner is None:
        return None
    require(
        isinstance(tuner, dict) and "priority" in tuner,
        'TUNER must be None or a dict like {"priority": "hp", "tolerance": 0.5}',
    )
    for key in tuner:
        require(
            key in ("priority", "tolerance"),
            f"TUNER: unknown key {key!r}{did_you_mean(key, ('priority', 'tolerance'))}",
        )
    _one_of(tuner["priority"], ("hp", *hit), "TUNER's 'priority'")
    tolerance = tuner.get("tolerance")
    require(
        tolerance is None
        or (isinstance(tolerance, int | float) and not isinstance(tolerance, bool)),
        f"TUNER's 'tolerance' must be a number of percentage points, not {tolerance!r}",
    )
    return tuner


def _check_mon(mon, name_of, allow_auto_nature=False):
    """Validate the fields a defender and an attacker share. `name_of(key)`
    is how the config names that field, for messages."""
    require(
        isinstance(mon["name"], str) and mon["name"].strip(),
        f"{name_of('name')} is missing",
        hint="give the Pokémon's name, or paste a set",
    )
    if not (allow_auto_nature and mon["nature"] is None):
        hint = "use None (no quotes) to auto-pick" if mon["nature"] == "None" else None
        if mon["nature"] not in NATURES:
            raise ConfigError(
                f"{name_of('nature')} {mon['nature']!r} isn't a nature"
                + did_you_mean(mon["nature"], NATURES),
                hint,
            )
    _one_of(mon["status"], STATUSES, name_of("status"))
    _bool(mon["ability_on"], name_of("ability_on"))
    boosted = mon["boosted_stat"]
    _one_of(boosted, (None, "atk", "def", "spa", "spd", "spe"), name_of("boosted_stat"))
    # @smogon/calc applies a forced boostedStat whatever the ability
    require(
        boosted is None or mon["ability"] in ("Protosynthesis", "Quark Drive"),
        f"{name_of('boosted_stat')} is set, but the ability is {mon['ability']!r}"
        " -- only Protosynthesis and Quark Drive have a boosted stat",
    )
    _sp(mon["sp"], name_of("sp"))


def _payload(mon) -> dict:
    """The bridge's Pokémon payload for a validated defender or attacker."""
    return {
        "name": mon["name"],
        "nature": mon["nature"],
        "item": mon["item"],
        "ability": mon["ability"],
        "abilityOn": mon["ability_on"],
        "boostedStat": mon["boosted_stat"],
        "status": mon["status"],
        "sp": mon["sp"],
    }


def _sp(sp, what):
    require(isinstance(sp, dict), f"{what} must be a dict like {{'atk': 32}}")
    for stat, value in sp.items():
        require(
            stat in STATS, f"{what}: unknown stat {stat!r}{did_you_mean(stat, STATS)}"
        )
        _int(value, 0, PER_STAT_CAP, f"{what}[{stat!r}]")
    total = sum(sp.values())
    require(total <= TOTAL_CAP, f"{what} adds up to {total} SP, over the 66-SP cap")


def _one_of(value, options, what):
    if value in options:
        return
    choices = ", ".join(repr(option) for option in options)
    named = [option for option in options if option is not None]
    raise ConfigError(
        f"{what} must be one of {choices}, not {value!r}" + did_you_mean(value, named)
    )


def _int(value, low, high, what):
    require(
        isinstance(value, int) and not isinstance(value, bool) and low <= value <= high,
        f"{what} must be a whole number from {low} to {high}, not {value!r}",
    )


def _bool(value, what):
    require(isinstance(value, bool), f"{what} must be True or False, not {value!r}")


def _see_example(defaults) -> str:
    name = "defend" if defaults is DEFEND_SETTINGS else "build"
    return f"see config/{name}.example.py for the current settings"
