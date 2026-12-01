# Settings for `python3 spread.py build`.
# Copy this file to config/build.py (spread.py does it for you on first run).
#
# Finds the cheapest SP spread (all six stats, 66 total, 32 per stat) and
# nature that meets every goal below, and prints it as a set you can paste
# straight into PKHeX / Showdown.

# The Pokémon you're building, as a pasted Showdown / PKHeX set. Species, item
# and ability are used; any SPs/EVs are ignored (they're what gets solved).
# Leave out the "Nature" line to let the solver try every nature, or keep it
# to fix one.
POKEMON = """
Garchomp @ Clear Amulet
Ability: Rough Skin
"""

# What the spread must do. Each goal names the other Pokémon as a pasted set,
# used exactly as written (species, item, ability, nature, SPs/EVs):
#   {"outspeed": SET}                     be strictly faster (a tie doesn't count)
#   {"ko": SET, "move": "Earthquake"}     KO it with your move
#   {"survive": SET, "move": "Moonblast"} survive its move
# Optional on "ko" / "survive":
#   "hits": 2     2HKO / survive two hits (Sitrus Berry and end-of-turn effects
#                 such as Leftovers apply in between, as with HITS elsewhere)
#   "rolls": 14   on at least 14 of the 16 damage rolls (default 16 = always)
#   "seeded": True  Leech Seed is on the target (ko) / on your Pokémon (survive)
GOALS = [
    {"outspeed": """
Urshifu-Rapid-Strike @ Choice Band
Ability: Unseen Fist
SPs: 32 Atk / 32 Spe
Jolly Nature
"""},
    {
        "ko": """
Flutter Mane @ Booster Energy
Ability: Protosynthesis
SPs: 2 HP / 32 SpA / 32 Spe
Timid Nature
""",
        "move": "Iron Head",
    },
    {
        "survive": """
Kingambit @ Black Glasses
Ability: Supreme Overlord
SPs: 32 Atk / 32 Spe
Adamant Nature
""",
        "move": "Kowtow Cleave",
    },
]

# Field conditions, shared by every goal. (Screens, Helping Hand and Friend
# Guard aren't offered here: they'd protect whichever side is defending, which
# flips between your KO and survive goals.)
GAME_TYPE = "Doubles"  # "Singles" or "Doubles" (Doubles weakens spread moves)
WEATHER = None  # "Sand", "Sun", "Rain", "Snow", "Harsh Sunshine", "Heavy Rain", "Strong Winds", or None
TERRAIN = None  # "Electric", "Grassy", "Misty", "Psychic", or None
