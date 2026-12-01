"""What changes the defender's HP besides the hits: end-of-turn effects and its
held berry, with the items and abilities that modify them.

Every rule follows Pokémon Showdown (data/conditions.ts, items.ts,
abilities.ts, moves.ts), and residuals() lists the end-of-turn effects in
Showdown's residual order: weather (1), Grassy Terrain (5.2), Leftovers /
Black Sludge (5.4), Leech Seed (8), poison / toxic (9), burn (10), then
Harvest (28.2), which survival_odds() applies after the rest.

One timing deliberately differs from Showdown: a berry is eaten as soon as
any end-of-turn effect drops HP to its threshold, not once they've all
resolved, as on cartridge (Smogon bug report "Timing of HP-restoring berries
in end-turn resolution", thread 3745483; Showdown's fix is PR #11337).
"""

from dataclasses import dataclass, replace
from fractions import Fraction

SUN = ("Sun", "Harsh Sunshine")
RAIN = ("Rain", "Heavy Rain")
SAND_IMMUNE_TYPES = {"Rock", "Ground", "Steel"}
SAND_IMMUNE_ABILITIES = (
    "Magic Guard",
    "Overcoat",
    "Sand Force",
    "Sand Rush",
    "Sand Veil",
)
# heal 1/3 at 1/4 HP (1/2 with Gluttony); the confusion they can cause is the
# defender's own problem when it moves, so it's not modelled
PINCH_BERRIES = (
    "Figy Berry",
    "Wiki Berry",
    "Mago Berry",
    "Aguav Berry",
    "Iapapa Berry",
)
UNNERVE = ("Unnerve", "As One (Glastrier)", "As One (Spectrier)")
# halve the first super-effective hit of their type (Chilan: any Normal hit),
# a quarter with Ripen -- the calc applies that; they're eaten doing it
RESIST_BERRIES = (
    "Babiri Berry",
    "Charti Berry",
    "Chilan Berry",
    "Chople Berry",
    "Coba Berry",
    "Colbur Berry",
    "Haban Berry",
    "Kasib Berry",
    "Kebia Berry",
    "Occa Berry",
    "Passho Berry",
    "Payapa Berry",
    "Rindo Berry",
    "Roseli Berry",
    "Shuca Berry",
    "Tanga Berry",
    "Wacan Berry",
    "Yache Berry",
)


@dataclass(frozen=True)
class Holder:
    """The defender as these rules see it: the bridge's facts plus the field."""

    types: tuple[str, ...]
    item: str | None
    ability: str | None
    status: str | None
    grounded: bool
    weather: str | None
    terrain: str | None
    unnerved: bool = False  # a foe has Unnerve / As One: no berries
    seeded: bool = False  # Leech Seed is on it

    @property
    def held(self) -> str | None:
        """The item, unless Klutz switches it off."""
        return None if self.ability == "Klutz" else self.item

    @property
    def effective_weather(self) -> str | None:
        """The weather as the defender's weather abilities feel it: a Utility
        Umbrella hides sun and rain (not sand or snow)."""
        if self.held == "Utility Umbrella" and self.weather in SUN + RAIN:
            return None
        return self.weather


def holder(result, field, unnerved=False, seeded=False) -> Holder:
    """The Holder for a bridge damage response's defender on `field`."""
    facts = result["holder"]
    return Holder(
        types=tuple(facts["types"]),
        item=facts["item"],
        ability=facts["ability"],
        status=facts["status"],
        grounded=facts["grounded"],
        weather=field["weather"],
        terrain=field["terrain"],
        unnerved=unnerved,
        seeded=seeded,
    )


def fraction(max_hp, n) -> int:
    """max_hp / n rounded down, but at least 1: how Showdown sizes every heal
    and chip below."""
    return max(1, max_hp // n)


def weather(h: Holder, max_hp) -> tuple[str, int] | None:
    """Order 1: sandstorm chip, or a weather ability's heal or damage."""
    if h.weather == "Sand":
        immune = (
            SAND_IMMUNE_TYPES.intersection(h.types)
            or h.ability in SAND_IMMUNE_ABILITIES
            or h.held == "Safety Goggles"
        )
        return None if immune else ("sandstorm", -fraction(max_hp, 16))
    if h.effective_weather in RAIN:
        if h.ability == "Dry Skin":
            return "Dry Skin", fraction(max_hp, 8)
        if h.ability == "Rain Dish":
            return "Rain Dish", fraction(max_hp, 16)
    if h.effective_weather in SUN and h.ability in ("Dry Skin", "Solar Power"):
        return h.ability, -fraction(max_hp, 8)
    if h.weather == "Snow" and h.ability == "Ice Body":
        return "Ice Body", fraction(max_hp, 16)
    return None


def grassy_terrain(h: Holder, max_hp) -> tuple[str, int] | None:
    """Order 5.2: Grassy Terrain heals 1/16 if grounded."""
    if h.terrain == "Grassy" and h.grounded:
        return "Grassy Terrain", fraction(max_hp, 16)
    return None


def leftovers(h: Holder, max_hp) -> tuple[str, int] | None:
    """Order 5.4: Leftovers heals 1/16; Black Sludge heals a Poison type 1/16
    and hurts anything else 1/8 (not through Magic Guard)."""
    if h.held == "Leftovers":
        return "Leftovers", fraction(max_hp, 16)
    if h.held == "Black Sludge":
        if "Poison" in h.types:
            return "Black Sludge", fraction(max_hp, 16)
        if h.ability != "Magic Guard":
            return "Black Sludge", -fraction(max_hp, 8)
    return None


def leech_seed(h: Holder, max_hp) -> tuple[str, int] | None:
    """Order 8: Leech Seed drains 1/8 (not through Magic Guard). Grass types
    can't be seeded at all."""
    if h.seeded and h.ability != "Magic Guard" and "Grass" not in h.types:
        return "Leech Seed", -fraction(max_hp, 8)
    return None


def status(h: Holder, max_hp, turn) -> tuple[str, int] | None:
    """Orders 9-10: poison 1/8, toxic n/16 on the n-th turn end (the 1/16 is
    floored first), burn 1/16 (1/32 with Heatproof). Poison Heal turns poison
    and toxic into a 1/8 heal; Magic Guard blocks the damage."""
    if h.status in ("psn", "tox") and h.ability == "Poison Heal":
        return "Poison Heal", fraction(max_hp, 8)
    if h.ability == "Magic Guard":
        return None
    if h.status == "psn":
        return "poison", -fraction(max_hp, 8)
    if h.status == "tox":
        return "toxic", -turn * fraction(max_hp, 16)
    if h.status == "brn":
        burn = fraction(max_hp, 16)
        return "burn", -(burn // 2 if h.ability == "Heatproof" else burn)
    return None


def _steps(h: Holder, max_hp, turn) -> list[tuple[str, int] | None]:
    """Every end-of-turn effect function's result, in Showdown's order."""
    return [
        weather(h, max_hp),
        grassy_terrain(h, max_hp),
        leftovers(h, max_hp),
        leech_seed(h, max_hp),
        status(h, max_hp, turn),
    ]


def residuals(h: Holder, max_hp, turn) -> list[tuple[str, int]]:
    """[(effect, HP change)] at the end of turn `turn`, in Showdown's order.
    Each applies on its own: the defender can faint, hit full HP or eat its
    berry between them."""
    return [step for step in _steps(h, max_hp, turn) if step]


def residual_steps(h: Holder, max_hp, turn) -> list[tuple[int, int]]:
    """residuals() as (HP change while the item is held, once it's gone):
    a knocked-off Leftovers stops healing, and losing Safety Goggles or a
    Utility Umbrella lets sand or a weather ability in."""
    lost = replace(h, item=None)
    pairs = zip(_steps(h, max_hp, turn), _steps(lost, max_hp, turn), strict=True)
    return [
        (held[1] if held else 0, gone[1] if gone else 0)
        for held, gone in pairs
        if held or gone
    ]


@dataclass(frozen=True)
class Berry:
    """The defender's held berry: a healing berry is eaten once HP drops to
    max_hp / eats_at or below; a resist berry (eats_at None) by the hit it
    weakens, which the bridge marks."""

    name: str
    eats_at: int | None  # 2: at half HP or below; 4: at a quarter
    heal: int  # HP restored on eating, Ripen and Cheek Pouch included
    regrow: Fraction = Fraction(0)  # Harvest's chance to restore it each turn end


def berry(h: Holder, max_hp) -> Berry | None:
    """The defender's berry, or None if it has none it can eat.

    Sitrus heals 1/4 and Oran 10 HP at half HP; the pinch berries (Figy,
    Wiki, Mago, Aguav, Iapapa) heal 1/3 at a quarter -- at half with Gluttony.
    Resist berries heal nothing themselves. Ripen doubles the heal, Cheek
    Pouch adds 1/3 on eating any berry, and Harvest restores an eaten berry at
    each turn end half the time (always in sun, even under a Utility
    Umbrella). Klutz or a foe's Unnerve / As One stops it being eaten.
    """
    if h.unnerved:
        return None
    if h.held == "Sitrus Berry":
        eats_at, heal = 2, fraction(max_hp, 4)
    elif h.held == "Oran Berry":
        eats_at, heal = 2, 10
    elif h.held in PINCH_BERRIES:
        eats_at, heal = (2 if h.ability == "Gluttony" else 4), fraction(max_hp, 3)
    elif h.held in RESIST_BERRIES:
        eats_at, heal = None, 0
    else:
        return None
    if h.ability == "Ripen":
        heal *= 2
    if h.ability == "Cheek Pouch":
        heal += fraction(max_hp, 3)
    regrow = Fraction(0)
    if h.ability == "Harvest":
        regrow = Fraction(1) if h.weather in SUN else Fraction(1, 2)
    return Berry(h.held, eats_at, heal, regrow)
