# config.py — edit these values, then run `python3 calc/multi/calc.py`.

DEFENDER_NAME = ...
DEFENDER_NATURE = (
    None  # explicit nature, or None to auto-pick the best of Bold/Calm/Serious
)
DEFENDER_ITEM = ...
DEFENDER_ABILITY = ...
DEFENDER_ABILITY_ON = False  # for abilities with an on/off state (Flash Fire, Unburden, Slow Start, Stakeout, Plus/Minus, ...)
DEFENDER_BOOSTED_STAT = None  # force Protosynthesis/Quark Drive onto "atk"/"def"/"spa"/"spd"/"spe"; None = auto (needs Sun / Electric Terrain / Booster Energy)
DEFENDER_STATUS = None  # "slp", "psn", "brn", "frz", "par", "tox", or None

EXISTING_HP_SP = 0  # SPs the defender already has invested in HP
EXISTING_DEF_SP = 0  # only relevant if any attacker's defensive_stat is "def"
EXISTING_SPD_SP = 0  # only relevant if any attacker's defensive_stat is "spd"
BUDGET = 32  # additional SP budget across HP + whichever of DEF/SPD are in play
# SP the defender has in stats this tool doesn't optimise, e.g.
# {"atk": 32, "spe": 2}. They count toward the 66-total SP cap (so BUDGET is
# trimmed to fit) and matter for Protosynthesis / Quark Drive, which boost the
# defender's highest stat. Keys: "atk", "spa", "spe" (DEF/SPD use EXISTING_*_SP).
DEFENDER_OTHER_SP = {}

# Paste a set exported from PKHeX ("Export Showdown") or the Showdown
# teambuilder to fill the defender fields above instead of typing them. Every
# field the set specifies (species, item, ability, nature, SPs/EVs) replaces
# the matching config value; its HP/DEF/SPD SPs are ignored (they're what's
# being optimised) and its Atk/SpA/Spe SPs become DEFENDER_OTHER_SP. Each
# attacker dict takes a "set" the same way (its moves are ignored -- move_name
# still picks the move). None = unused.
DEFENDER_SET = None

# ATTACKERS: 2 to 4 entries. Each is one attacker+move pairing whose damage
# gets summed against the shared defender above. To add another attacker (up
# to 4), copy one of the dicts below and append it to the list; to remove one
# (down to a minimum of 2), delete its dict. Attackers can freely mix
# physical (def-hitting) and special (spd-hitting) moves — even with just 2
# attackers, one hitting def and the other spd is a normal case, not an edge
# case. There are only two possible defensive stats in the game no matter how
# many attackers you add — the search is always over HP + whichever of
# DEF/SPD your attackers' moves actually hit.
ATTACKERS = [
    {
        "name": ...,
        "set": None,  # or a pasted PKHeX/Showdown set (see DEFENDER_SET)
        "nature": ...,
        "item": ...,  # or None
        "ability": ...,  # or None
        "ability_on": False,  # see DEFENDER_ABILITY_ON
        "boosted_stat": None,  # see DEFENDER_BOOSTED_STAT
        "status": None,  # "slp", "psn", "brn", "frz", "par", "tox", or None
        "sp": {"atk": 32},  # e.g. {"atk": 32}
        "attacking_stat": "atk",  # "atk", "spa", or "def" (Body Press) — which stat this move uses
        "boost": 0,  # attacker's stage boost (-6 to +6) on attacking_stat
        "move_name": ...,
        "move_is_crit": False,
        "defensive_stat": "def",  # "def" or "spd" — which stat this move hits
        "defender_boost": 0,  # defender's stage boost (-6 to +6) on defensive_stat
    },
    {
        "name": ...,
        "set": None,  # or a pasted PKHeX/Showdown set (see DEFENDER_SET)
        "nature": ...,
        "item": ...,  # or None
        "ability": ...,  # or None
        "ability_on": False,  # see DEFENDER_ABILITY_ON
        "boosted_stat": None,  # see DEFENDER_BOOSTED_STAT
        "status": None,
        "sp": {"spa": 32},
        "attacking_stat": "spa",
        "boost": 0,
        "move_name": ...,
        "move_is_crit": False,
        "defensive_stat": "spd",
        "defender_boost": 0,
    },
]

# How the attackers combine. "sum": they all hit in the same turn, so the
# defender must take their damage together (e.g. a doubles double-target).
# "each": separate threats -- the defender must take each hit on its own, so
# the spread minimises the worst single hit instead of the total.
COMBINE = "sum"

GAME_TYPE = "Singles"  # "Singles" or "Doubles"
WEATHER = None  # "Sand", "Sun", "Rain", "Snow", "Harsh Sunshine", "Heavy Rain", "Strong Winds", or None
TERRAIN = None  # "Electric", "Grassy", "Misty", "Psychic", or None
IS_REFLECT = False
IS_LIGHT_SCREEN = False
IS_AURORA_VEIL = False  # active for the defender's side
IS_HELPING_HAND = False  # active for the attackers' side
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
# count as surviving (survive.py, and TUNER without a tolerance). With several
# attackers every roll combination is weighed exactly: the chance of surviving
# their combined damage must be at least SURVIVE_ROLLS/16. 16 = survive even
# the summed max rolls.
SURVIVE_ROLLS = 16

# Among all spreads within TOLERANCE percentage points of the optimal combined
# damage, pick the one that maximises PRIORITY's SP instead of the outright
# lowest-damage spread. Omit TOLERANCE to instead maximise PRIORITY's SP among
# only the spreads that survive the combined damage. Set TUNER to None to
# disable. PRIORITY must be "hp" or a defensive stat some attacker actually
# hits ("def"/"spd").
TUNER = None
# TUNER = {"priority": "hp", "tolerance": 0.5}
# TUNER = {"priority": "hp"}  # no tolerance -> max SP among surviving spreads
