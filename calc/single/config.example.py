# config.py — edit these values, then run `python3 calc/single/calc.py`.

DEFENDER_NAME = "Arceus"
DEFENDER_NATURE = "Adamant"  # or None to auto-pick a nature that boosts DEFENSIVE_STAT
# (also runs and prints a second pass with the neutral "Serious" nature for comparison)
DEFENDER_ITEM = "Life Orb"
DEFENDER_ABILITY = "Multitype"
DEFENDER_ABILITY_ON = False  # for abilities with an on/off state (Flash Fire, Unburden, Slow Start, Stakeout, Plus/Minus, ...)
DEFENDER_BOOSTED_STAT = None  # force Protosynthesis/Quark Drive onto "atk"/"def"/"spa"/"spd"/"spe"; None = auto (needs Sun / Electric Terrain / Booster Energy)
DEFENDER_STATUS = None  # "slp", "psn", "brn", "frz", "par", "tox", or None

# Physical moves usually hit "def", special moves usually hit "spd" — but a few
# break that rule (Psyshock, Psystrike, Secret Sword hit "def" despite being
# special). Set whichever one actually applies to your move.
DEFENSIVE_STAT = "def"  # "def" or "spd" — which stat the move hits
DEFENDER_BOOST = (
    0  # defender's stage boost (-6 to +6) on DEFENSIVE_STAT, e.g. Iron Defense
)

EXISTING_HP_SP = 0  # SPs the defender already has invested in HP
EXISTING_DEF_SP = 0  # SPs the defender already has invested in DEFENSIVE_STAT
BUDGET = (
    32  # additional SP budget to spend across HP + DEFENSIVE_STAT (each capped at 32)
)
# SP the defender has in stats this tool doesn't optimise, e.g.
# {"atk": 32, "spe": 2}. They count toward the 66-total SP cap (so BUDGET is
# trimmed to fit) and matter for Protosynthesis / Quark Drive, which boost the
# defender's highest stat. Keys: "atk", "spa", "spe", or the other defensive stat.
DEFENDER_OTHER_SP = {}

ATTACKER_NAME = "Sneasler"
ATTACKER_NATURE = "Adamant"
ATTACKER_ITEM = "White Herb"  # or None
ATTACKER_ABILITY = None
ATTACKER_ABILITY_ON = False  # for abilities with an on/off state (Flash Fire, Unburden, Slow Start, Stakeout, Plus/Minus, ...)
ATTACKER_BOOSTED_STAT = None  # force Protosynthesis/Quark Drive onto "atk"/"def"/"spa"/"spd"/"spe"; None = auto (needs Sun / Electric Terrain / Booster Energy)
ATTACKER_STATUS = None  # "slp", "psn", "brn", "frz", "par", "tox", or None
ATTACKER_SP = {"atk": 32}  # e.g. {"atk": 32}

# Body Press deals damage off the attacker's own "def" instead of "atk" —
# set ATTACKING_STAT to "def" here so ATTACKER_BOOST (e.g. Iron Defense)
# applies correctly.
ATTACKING_STAT = "atk"  # "atk", "spa", or "def" — which stat the move uses
ATTACKER_BOOST = (
    0  # attacker's stage boost (-6 to +6) on ATTACKING_STAT, e.g. Swords Dance
)

MOVE_NAME = "Close Combat"
MOVE_IS_CRIT = False

# Paste a set exported from PKHeX ("Export Showdown") or the Showdown
# teambuilder to fill the fields above instead of typing them. Every field the
# set specifies (species, item, ability, nature, SPs/EVs) replaces the matching
# config value; moves are ignored (MOVE_NAME still picks the move). For the
# defender, the set's HP and DEFENSIVE_STAT SPs are ignored -- those are what's
# being optimised -- and its other SPs become DEFENDER_OTHER_SP. None = unused.
# ATTACKER_SET = """
# Kingambit @ Black Glasses
# Ability: Supreme Overlord
# SPs: 2 HP / 32 Atk / 32 Spe
# Adamant Nature
# """
ATTACKER_SET = None
DEFENDER_SET = None

# Terrain works the same whether it came from a move or an ability — e.g. set
# ATTACKER_ABILITY to "Hadron Engine" and TERRAIN to "Electric" and its Special
# Attack boost is applied automatically.
GAME_TYPE = "Singles"  # "Singles" or "Doubles"
WEATHER = None  # "Sand", "Sun", "Rain", "Snow", "Harsh Sunshine", "Heavy Rain", "Strong Winds", or None
TERRAIN = None  # "Electric", "Grassy", "Misty", "Psychic", or None
IS_REFLECT = False
IS_LIGHT_SCREEN = False
IS_AURORA_VEIL = False  # active for the defender's side
IS_HELPING_HAND = False  # active for the attacker's side
IS_FRIEND_GUARD = False  # active for the defender's side

# Percent of max HP the defender has already lost before this hit (hazards,
# recoil, an earlier attack). Survival checks then need the damage to stay
# under the HP that's left. E.g. 12.5 = Stealth Rock (neutral), 25 = Stealth
# Rock (2x weak), 10 = Life Orb recoil. 0 = full HP.
PRIOR_DAMAGE_PCT = 0

# How many times the attack lands before the defender gets to act again
# (in multi: how many turns every attacker hits). Between hits a held Sitrus
# Berry heals 1/4 HP once it drops to half, and between turns Leftovers /
# Black Sludge / Grassy Terrain / sandstorm / burn / poison apply -- all read
# from the fields above. Survival checks then mean surviving every hit.
HITS = 1

# How many of the 16 damage rolls the defender must survive for a spread to
# count as surviving (survive.py, and TUNER without a tolerance). 16 = survive
# even the max roll; 15 = may lose only to the single highest roll; and so on.
SURVIVE_ROLLS = 16

# Among all spreads within TOLERANCE percentage points of optimal, pick the one
# that maximises PRIORITY's SP instead of the outright lowest-damage spread.
# Omit TOLERANCE to instead maximise PRIORITY's SP among only the spreads
# that survive the hit. Set TUNER to None to disable.
TUNER = None
# TUNER = {"priority": "hp", "tolerance": 0.5}  # priority: "hp" or DEFENSIVE_STAT
# TUNER = {"priority": "hp"}  # no tolerance -> max SP among surviving spreads
