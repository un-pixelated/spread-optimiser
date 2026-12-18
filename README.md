# Pokémon Champions Defensive SP Optimiser

Finds the HP / Def / SpD spread that takes the least damage from one to four attacks, the fewest SP that survive them, and the cheapest full spread that meets a list of speed, KO and survival goals. Uses [@smogon/calc](https://www.npmjs.com/package/@smogon/calc) via a small Node bridge (`bridge.js`).

## Mechanics

Damage uses @smogon/calc's Pokémon Champions mode: the Champions Pokédex, moves,
items and abilities, with SP read as they are. If a config names something that
isn't in Champions (say Flutter Mane or a Choice Band), the whole run switches to
Scarlet/Violet mechanics instead and says so on the first line:

```
Note: Flutter Mane, Choice Band aren't in Pokémon Champions -- using Scarlet/Violet mechanics.
```

Mixing the two isn't possible: Champions mode leaves out the rules for things that
aren't in the game, so a Choice Band would silently do nothing. A name that's in
neither gets a "did you mean" error as usual.

> [!WARNING]
> This is a vibe-coded project. Every line of it was written by an LLM, including this
> warning. Verify outputs against [the Champions damage calculator](https://calc.pokemonshowdown.com/champions.html) before
> trusting a spread it gives you. There exist some known issues which are being worked
> upon, but there also exist unknown bugs.

## Setup

Needs Python 3.10+ and Node.js.

```bash
pip install -r requirements.txt   # rich, for the coloured output
npm install
```

Output is coloured in a terminal and plain when piped to a file; set
`NO_COLOR=1` to turn colour off.

## Usage

```bash
python3 spread.py optimise   # the spread within BUDGET that takes the least damage
python3 spread.py survive    # the fewest SP that survive the attacks
python3 spread.py frontier   # the best spread at every SP total
python3 spread.py build      # the cheapest spread + nature meeting every goal
```

The first three read `config/defend.py`; `build` reads `config/build.py`. On the
first run each file is created from its `config/*.example.py` template, so you
can fill it in and run again. Your config files are gitignored, so edit them
freely.

If something in a config is wrong, the tool names the setting and says what's
wrong with it (with a "did you mean" for misspelt Pokémon, moves, items,
abilities and natures) instead of printing a stack trace.

## Defending: `optimise`, `survive`, `frontier`

A minimal `config/defend.py`:

```python
DEFENDER_NAME = "Incineroar"
DEFENDER_NATURE = None  # None: try Bold / Calm / Serious and keep the best
DEFENDER_ITEM = "Sitrus Berry"
DEFENDER_ABILITY = "Intimidate"
DEFENDER_SP = {"atk": 4, "spe": 2}
BUDGET = 32

ATTACKERS = [
    {"name": "Garchomp", "nature": "Adamant", "item": "Soft Sand",
     "sp": {"atk": 32}, "move": "Earthquake"},
    {"name": "Gholdengo", "nature": "Modest", "item": "Choice Scarf",
     "sp": {"spa": 32}, "move": "Shadow Ball"},
]
```

- **Defender**: name, nature, item and ability. Optional: `DEFENDER_STATUS`,
  `DEFENDER_ABILITY_ON` for on/off abilities like Flash Fire or Unburden, and
  `DEFENDER_BOOSTED_STAT` to force a Protosynthesis / Quark Drive stat (by
  default it activates under Sun, Electric Terrain or Booster Energy). Base HP
  comes from the species data.
- **`DEFENDER_SP`**: SP already invested. HP and whichever of Def / SpD the
  attacks hit are where the search starts. Every other stat is left as it is,
  but still counts toward the 66-SP cap and decides which stat Protosynthesis /
  Quark Drive boosts.
- **`BUDGET`**: extra SP that `optimise` spends on HP plus the stat(s) hit,
  each capped at 32. It's trimmed to whatever still fits under 66.
- **`ATTACKERS`**: one to four attacks. Each one needs `name` and `move`, and
  usually `nature`, `item`, `ability` and `sp`. Optional keys: `boost`,
  `defender_boost` (the defender's boost on the stat this move hits), `crit`,
  `status`, `ability_on`, `boosted_stat` and `set`. You don't say which stat a
  move uses or hits; that's read from the move, so Body Press uses Def and
  Psyshock hits Def.
- **`COMBINE`**: `"sum"` (the default) means every attacker hits in the same
  turn and their damage adds up. `"each"` treats them as separate threats: the
  spread minimises the worst single hit, and surviving means surviving each one
  on its own.
- **Field**: `GAME_TYPE`, `WEATHER`, `TERRAIN`. Optional: `IS_REFLECT`,
  `IS_LIGHT_SCREEN`, `IS_AURORA_VEIL`, `IS_FRIEND_GUARD` (defender's side) and
  `IS_HELPING_HAND` (attackers' side). A terrain also powers abilities, so
  Hadron Engine with `TERRAIN = "Electric"` gets its SpA boost.
- **`SURVIVE_ROLLS`**: how many of the 16 damage rolls the defender must
  survive (16 = even the max roll). With several attackers, every combination
  of their rolls is weighed exactly.
- **`HITS`**: how many times every attack lands. Between hits the defender's
  berry heals as soon as HP drops low enough, roll by roll (the Showdown calc's
  KO text doesn't model this): Sitrus (¼ HP) and Oran (10 HP) at half, and
  Figy / Wiki / Mago / Aguav / Iapapa (⅓ HP) at a quarter, or at half with
  Gluttony. Ripen doubles the heal, Cheek Pouch adds ⅓, Harvest regrows an
  eaten berry half the time each turn (always in sun), and Klutz or an
  attacker's Unnerve / As One stops it. Between turns, in game order:
  sandstorm, Rain Dish / Dry Skin / Ice Body / Solar Power, Grassy Terrain,
  Leftovers / Black Sludge, Leech Seed, then poison / toxic / burn (Poison Heal, Magic
  Guard, Heatproof, Overcoat, Safety Goggles, Utility Umbrella and Klutz
  respected). The rules live in `optimiser/effects.py`.
  Whatever `HITS` is, a printed spread that lives more than one hit gets a
  `Lives` line: how many hits in a row it survives (turns, with several
  attackers in `"sum"`), on `SURVIVE_ROLLS` and with all of the above, up to
  10 (shown as `10+`).
- **Resist berries** (Occa, Yache, Chilan, …): the berry halves only the first
  hit it weakens, then it's eaten (Harvest can regrow it). Later hits -- the
  next attacker's in `COMBINE = "sum"`, or the next of `HITS` -- deal full
  damage, and the damage and survival numbers reflect that. Each `Calc` line
  is the calc's own range and KO chance for that attack alone, so it still
  includes the berry.
- **Knock Off** removes the defender's item after its hit (unless Sticky Hold,
  a Mega Stone, or another item it can't remove), before a Sitrus Berry could be eaten, as in
  Showdown. Later hits use the damage without the item -- a second Knock Off is
  1x, Assault Vest / Eviolite stop helping -- Leftovers stops healing, and
  Harvest can't bring a knocked-off berry back.
- **`PRIOR_DAMAGE_PCT`**: % of max HP already lost (12.5 = Stealth Rock, 10 =
  Life Orb recoil). Survival checks then use the HP that's left.
- **`DEFENDER_SEEDED`**: `True` if Leech Seed is on the defender: it loses ⅛
  HP at each turn end (with `HITS` > 1), after Leftovers and before poison /
  burn. Magic Guard blocks it, and Grass types can't be seeded.
- **`TUNER`** (`optimise` only): `{"priority": "hp", "tolerance": 0.5}` picks,
  among spreads within 0.5 points of the best, the one with the most SP in
  `priority` (`"hp"` or a stat the attacks hit). Without `tolerance` it picks
  among the spreads that survive.
- **`DEFENDER_SET`** and per-attacker **`"set"`**: paste a set exported from
  PKHeX ("Export Showdown") or the Showdown teambuilder instead of typing the
  fields. Species, item, ability, nature and SP replace the config's values;
  moves are ignored. For the defender, the set's HP and the stats being
  optimised are dropped, so the search re-spends them. An `SPs:` line is read
  as SP. An `EVs:` line is read as SP when it fits the Champions caps, and
  otherwise as mainline EVs, converted to the SP giving the same level-50
  stat ((EV + 4) ÷ 8 rounded down, so 4 → 1 and 252 → 32).

What each command does with that config:

- **`optimise`** prints the lowest-damage spread within `BUDGET` (plus the
  `TUNER` pick). With `DEFENDER_NATURE = None` it shows the best of Bold / Calm
  / Serious, then neutral Serious for comparison.
- **`survive`** ignores `BUDGET` / `TUNER` and finds the fewest added SP that
  survive (ties go to more HP), or the best it can do if nothing survives.
- **`frontier`** shows the best spread at every SP total: where surviving
  first becomes possible, where it meets `SURVIVE_ROLLS`, where it becomes
  certain, and how much each SP past that still buys. It's handy for deciding
  whether the last 20 SP belong in Speed or Attack.

Every search point goes to `outputs/outputs.txt`.

## Full-spread solver

The question it answers: *"I want this Pokémon to outspeed X, OHKO Y, and survive Z — what's the cheapest spread and nature, and how much SP is left?"* Those goals compete for the same 66 SP and the same nature, so tuning one by hand breaks another.

```bash
python3 spread.py build
```

Settings live in `config/build.py`. Paste your Pokémon (species/item/ability; leave out the Nature line to try all 25) and a list of `GOALS`, each naming the other Pokémon as a pasted Showdown/PKHeX set:

```python
GOALS = [
    {"outspeed": HYDREIGON},
    {"ko": GHOLDENGO, "move": "Earthquake"},
    {"survive": KINGAMBIT, "move": "Kowtow Cleave"},
    {"survive": KINGAMBIT, "move": "Kowtow Cleave", "hits": 2, "rolls": 15},  # optional knobs
]
```

`"hits"` is a 2HKO / surviving that many hits, `"rolls"` the damage rolls (of 16) that must work, and `"seeded": True` puts Leech Seed on the target (KO goals) or on your Pokémon (survive goals).

Which stat each move uses or hits is detected automatically (Psyshock hits Def, Body Press, ...). The answer prints as a ready-to-paste set, followed by every goal re-checked against the full spread:

```
Garchomp @ Life Orb
Ability: Rough Skin
SPs: 20 Atk / 29 Spe
Jolly Nature

  Nature    Jolly  (also works: Naive, Hasty)
  SP used   49 of 66  (17 left to spend)

GOALS
  ✓  Outspeed Hydreigon  166 vs 165 Speed
  ✓  KO Gholdengo        Earthquake: up to 120.4%, OHKO on 100.0% of rolls
  ✓  Survive Kingambit   Kowtow Cleave: up to 67.2%, survives 100.0% of rolls
```

If nothing fits, it says which goal is impossible on its own, or how far over 66 the cheapest combination is.

## Formatting

```bash
pip install black ruff && npm install
black . && ruff check --fix . && npx prettier --write bridge.js
```

## Tests

```bash
python3 -m unittest discover tests
```

Unit tests for the spread engine, plus end-to-end runs of all four commands against fixed configs compared to `tests/golden/`. After an intentional output change, regenerate with `UPDATE_GOLDEN=1 python3 -m unittest discover tests` and review the diff.

## License

Copyright (C) 2026 un-pixelated

Licensed under the [GNU Affero General Public License v3.0 or later](LICENSE). If you modify this program and let others use it, including over a network, you must offer them the source of your version under the same license.
