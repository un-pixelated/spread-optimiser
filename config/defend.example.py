# Settings for `python3 spread.py optimise | survive | frontier`.
# Copy this file to config/defend.py (spread.py does it for you on first run).

# The Pokémon whose bulk is being optimised.
DEFENDER_NAME    = "Garchomp"
DEFENDER_NATURE  = None  # None: try Bold / Calm / Serious and keep the best
DEFENDER_ITEM    = "Sitrus Berry"
DEFENDER_ABILITY = "Rough Skin"

# SP the defender already has. HP and the stats the attacks hit are the
# starting point for the search; every other stat stays as it is (and still
# counts toward the 66-SP cap), e.g. {"hp": 4, "atk": 32, "spe": 2}.
DEFENDER_SP = {}

# Extra SP to spend on HP + the stat(s) the attacks hit (optimise only).
BUDGET = 32

# 1 to 4 attacks to defend against. Which stat each move uses and hits is
# detected from the move (Body Press uses Def, Psyshock hits Def, ...).
ATTACKERS = [
    {
        "name": "Kingambit",
        "nature": "Adamant",
        "item": "Black Glasses",
        "ability": "Supreme Overlord",
        "sp": {"atk": 32},
        "move": "Kowtow Cleave",
    },
    # Optional keys on any attacker:
    #   "boost": 2             stage boost on the stat the move uses (-6 to 6)
    #   "defender_boost": 1    the defender's boost on the stat this move hits
    #   "crit": True           a critical hit
    #   "status": "brn"        "slp", "psn", "brn", "frz", "par", "tox"
    #   "ability_on": True     on/off abilities: Flash Fire, Unburden, Stakeout, ...
    #   "boosted_stat": "atk"  force Protosynthesis / Quark Drive onto one stat
    #   "set": SET             a pasted PKHeX / Showdown set (see DEFENDER_SET)
]

# "sum": every attacker hits in the same turn and the damage adds up.
# "each": separate threats; the defender must survive each one on its own.
COMBINE = "sum"

# Field.
GAME_TYPE = "Singles"  # "Singles" or "Doubles"
WEATHER   = None       # "Sun", "Rain", "Sand", "Snow", "Harsh Sunshine", "Heavy Rain", "Strong Winds"
TERRAIN   = None       # "Electric", "Grassy", "Misty", "Psychic"

# Survival.
SURVIVE_ROLLS    = 16     # damage rolls (of 16) to survive; 15 = may lose to the top roll
HITS             = 1      # times every attack lands; Sitrus Berry and end-of-turn effects apply between
PRIOR_DAMAGE_PCT = 0      # % HP already lost: 12.5 = Stealth Rock, 10 = Life Orb recoil
DEFENDER_SEEDED  = False  # Leech Seed drains 1/8 at each turn end (with HITS > 1)

# optimise only: among spreads within `tolerance` points of the best, take the
# one with the most SP in `priority` ("hp" or a stat the attacks hit). Leave
# out `tolerance` to choose among the spreads that survive instead.
TUNER = None  # e.g. {"priority": "hp", "tolerance": 0.5}

# --- Optional settings (defaults shown) --------------------------------------
# DEFENDER_STATUS       = None   # "slp", "psn", "brn", "frz", "par", "tox"
# DEFENDER_ABILITY_ON   = False  # on/off abilities: Flash Fire, Unburden, ...
# DEFENDER_BOOSTED_STAT = None   # force Protosynthesis / Quark Drive onto a stat
# IS_REFLECT            = False  # screens on the defender's side
# IS_LIGHT_SCREEN       = False
# IS_AURORA_VEIL        = False
# IS_FRIEND_GUARD       = False
# IS_HELPING_HAND       = False  # on the attackers' side
#
# Paste a set from PKHeX ("Export Showdown") or the Showdown teambuilder to
# fill in the defender. Its species / item / ability / nature replace the
# fields above; its HP and the stats being optimised are ignored and its other
# SP become DEFENDER_SP. Moves are ignored.
# DEFENDER_SET = """
# Garchomp @ Rocky Helmet
# Ability: Rough Skin
# SPs: 32 Atk / 2 Spe
# Jolly Nature
# """
