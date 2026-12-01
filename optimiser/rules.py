"""Pokémon Champions rules: the SP caps, spread enumeration, HP and natures."""

# Champions caps SP two ways: 32 per stat and 66 in total. iter_spreads() is
# the one place either cap is enforced.
PER_STAT_CAP = 32
TOTAL_CAP = 66

STATS = ("hp", "atk", "def", "spa", "spd", "spe")

# (raised, lowered) stat of every non-neutral nature.
NATURE_EFFECTS = {
    "Lonely": ("atk", "def"),
    "Brave": ("atk", "spe"),
    "Adamant": ("atk", "spa"),
    "Naughty": ("atk", "spd"),
    "Bold": ("def", "atk"),
    "Relaxed": ("def", "spe"),
    "Impish": ("def", "spa"),
    "Lax": ("def", "spd"),
    "Timid": ("spe", "atk"),
    "Hasty": ("spe", "def"),
    "Jolly": ("spe", "spa"),
    "Naive": ("spe", "spd"),
    "Modest": ("spa", "atk"),
    "Mild": ("spa", "def"),
    "Quiet": ("spa", "spe"),
    "Rash": ("spa", "spd"),
    "Calm": ("spd", "atk"),
    "Gentle": ("spd", "def"),
    "Sassy": ("spd", "spe"),
    "Careful": ("spd", "spa"),
}
NATURES = {*NATURE_EFFECTS, "Bashful", "Docile", "Hardy", "Quirky", "Serious"}

STATUSES = (None, "slp", "psn", "brn", "frz", "par", "tox")
TERRAINS = (None, "Electric", "Grassy", "Misty", "Psychic")
WEATHERS = (
    None,
    "Sand",
    "Sun",
    "Rain",
    "Snow",
    "Harsh Sunshine",
    "Heavy Rain",
    "Strong Winds",
)
GAME_TYPES = ("Singles", "Doubles")


def calc_hp(base: int, sp: int) -> int:
    """Level-50 HP in Champions: base + SP + 75."""
    return base + sp + 75


def nature_modifier(nature, stat) -> int:
    """+1 if `nature` raises `stat`, -1 if it lowers it, else 0."""
    raised, lowered = NATURE_EFFECTS.get(nature, (None, None))
    return (stat == raised) - (stat == lowered)


def max_total(existing: dict, fixed: int = 0) -> int:
    """The most SP a search can add on top of `existing` (its tracked stats,
    each capped at 32) when `fixed` SP already sit in untracked stats."""
    ceiling = min(PER_STAT_CAP * len(existing), TOTAL_CAP - fixed)
    return ceiling - sum(existing.values())


def iter_spreads(existing, stats, total, fixed=0):
    """Yield every valid (spread, deltas) adding exactly `total` SP.

    `existing` maps "hp" and each stat in `stats` (a sorted subset of
    def/spd) to the SP already invested; `spread` holds the new absolute SP
    and `deltas` what was added. `fixed` SP in untracked stats count toward the
    66 total. Order: each stat's delta ascending, outermost first.
    """
    for stat_deltas in _delta_tuples(total, len(stats)):
        deltas = {
            "hp": total - sum(stat_deltas),
            **dict(zip(stats, stat_deltas, strict=True)),
        }
        spread = {stat: existing[stat] + d for stat, d in deltas.items()}
        if max(spread.values()) > PER_STAT_CAP:
            continue
        if sum(spread.values()) + fixed > TOTAL_CAP:
            continue
        yield spread, deltas


def _delta_tuples(total, n):
    """Every n-tuple of non-negative ints summing to at most `total`."""
    if n == 0:
        yield ()
        return
    for first in range(total + 1):
        for rest in _delta_tuples(total - first, n - 1):
            yield (first, *rest)
