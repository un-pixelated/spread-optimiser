# Pokémon Champions Defensive SP Optimiser

Finds the HP/DEF (or HP/SPD) split that minimises the % HP a given attack deals, within an SP budget. Uses [@smogon/calc](https://www.npmjs.com/package/@smogon/calc) via a small Node bridge (`bridge.js`).

> [!WARNING]
> This is a vibe-coded project. Every line of it was written by an LLM, including this
> warning. Verify outputs against [the Champions damage calculator](https://calc.pokemonshowdown.com/champions.html) before
> trusting a spread it gives you. There exist some known issues which are being worked
> upon, but there also exist unknown bugs.

## Setup

```bash
npm install
```

## Single attacker

First time only — `calc/single/config.py` is gitignored (personal values):

```bash
cp calc/single/config.example.py calc/single/config.py
```

Edit it, then:

```bash
python3 calc/single/calc.py
```

Config fields, in order:

1. **Defender** — name, nature (`None` to auto-pick), item, ability (+ `DEFENDER_ABILITY_ON` for on/off abilities like Flash Fire/Unburden, `DEFENDER_BOOSTED_STAT` to force a Protosynthesis/Quark Drive stat; `None` = auto, active under Sun / Electric Terrain / Booster Energy), status (`"slp"`/`"psn"`/`"brn"`/`"frz"`/`"par"`/`"tox"`/`None`). Base HP is pulled from species data automatically.
2. **`DEFENSIVE_STAT`** — `"def"` or `"spd"`, whichever the move hits (usually `def` for physical, `spd` for special; exceptions like Psyshock/Psystrike/Secret Sword hit `def`). Plus `DEFENDER_BOOST` (-6 to +6) on that stat.
3. **`EXISTING_HP_SP` / `EXISTING_DEF_SP`** — SPs the defender already has invested. **`DEFENDER_OTHER_SP`** — SPs in stats that aren't being optimised (e.g. `{"atk": 32, "spe": 2}`): they count toward the 66-SP total (trimming `BUDGET` to fit) and decide which stat Protosynthesis / Quark Drive boosts.
4. **`BUDGET`** — additional SPs to spend across HP + the defensive stat (each capped at 32).
5. **Attacker** — name, nature, item, ability (+ `ATTACKER_ABILITY_ON` / `ATTACKER_BOOSTED_STAT`, as for the defender), status, SPs (e.g. `{"atk": 32}`).
6. **`ATTACKING_STAT`** — `"atk"`, `"spa"`, `"def"` (e.g. Body Press), or `"spd"`. Plus `ATTACKER_BOOST` (-6 to +6) on that stat.
7. **Move** — name, crit flag.
8. **`TERRAIN`** — `"Electric"`/`"Grassy"`/`"Misty"`/`"Psychic"`/`None`. Also applies from an ability (e.g. Hadron Engine + Electric terrain).
9. **Field** — game type, weather, screens (`IS_REFLECT`, `IS_LIGHT_SCREEN`, `IS_AURORA_VEIL`), Helping Hand, Friend Guard.
10. **`TUNER`** (optional) — `None`, or `{"priority": "hp"|DEFENSIVE_STAT, "tolerance": <pp>}` to pick the spread maximising `priority`'s SP among all spreads within `tolerance` of optimal.

11. **`SURVIVE_ROLLS`** — how many of the 16 damage rolls the defender must survive (default 16 = survive even the max roll; 15 = may lose only to the top roll, ...). Used by `survive.py` and by `TUNER` without a tolerance.
12. **`PRIOR_DAMAGE_PCT`** — % of max HP already lost before the hit (12.5 = neutral Stealth Rock, 25 = 2× Stealth Rock, 10 = Life Orb recoil). Survival checks then use the HP that's left; "% remaining" accounts for it.
13. **`HITS`** — how many times the attack lands (default 1). With 2+, survival means surviving every hit: a held Sitrus Berry heals ¼ HP once the defender drops to half (exactly, roll by roll — something the Showdown calc's KO text doesn't model), and between turns Leftovers / Black Sludge / Grassy Terrain / sandstorm / burn / poison / toxic apply, all read from the fields you've already set.
14. **`ATTACKER_SET` / `DEFENDER_SET`** (optional) — paste a set exported from PKHeX ("Export Showdown") or the Showdown teambuilder instead of filling the fields by hand. Every field the set contains (species, item, ability, nature, SPs) replaces the config value; moves are ignored. For the defender, the set's HP and `DEFENSIVE_STAT` SPs are ignored (they're what gets optimised) and its other SPs become `DEFENDER_OTHER_SP`, so the optimiser re-spends whatever is left under 66. An `SPs:` line is read as SP; an `EVs:` line is read as SP when it fits the Champions caps (≤32 each, ≤66 total), otherwise as mainline EVs converted to the same level-50 stat (EV ÷ 8, so 252 → 31).

**Output**: console prints the optimal spread; `outputs/outputs.txt` logs every split tried.

## Minimum SP to survive

```bash
python3 calc/single/survive.py
```

Same config, ignoring `BUDGET`/`TUNER`. Searches every valid split from the existing SPs up and reports the smallest addition that survives the hit (its max roll, or at least `SURVIVE_ROLLS` of 16 rolls) — or says so if even 32/32 can't. The full search goes to `outputs/outputs.txt`.

## SP frontier

```bash
python3 calc/single/frontier.py
python3 calc/multi/frontier.py
```

Same config as the optimiser, nothing new to set. Shows the best spread at every total SP added — where surviving first becomes possible, where it meets `SURVIVE_ROLLS`, where it becomes certain, and how much each extra SP past that point still buys. Handy for deciding whether the last 20 SP are better spent on Speed or Attack. The console shows every 8 SP plus those milestones; the full frontier goes to `outputs/outputs.txt`.

## Multiple attackers

For several threats (multiple attackers, or one attacker with multiple moves) — minimising their _combined_ damage, or treating each as a separate hit to survive:

```bash
cp calc/multi/config.example.py calc/multi/config.py
python3 calc/multi/calc.py
```

Config fields:

1. **Defender** — as above, but nature `None` auto-picks the best of Bold/Calm/Serious by comparing total damage. Existing SPs: `EXISTING_HP_SP`, `EXISTING_DEF_SP`, `EXISTING_SPD_SP`, plus `DEFENDER_OTHER_SP` for Atk/SpA/Spe (as above; a defensive stat no attacker hits keeps its `EXISTING_*_SP`, which also counts toward 66). `BUDGET` is shared across all attackers. Champions caps SP at 32/stat and 66 total — both are validated.
2. **`ATTACKERS`** — list of 2-4 attacker+move dicts (name/nature/item/ability/`ability_on`/`boosted_stat`/status/SPs, `attacking_stat` — `"def"` for Body Press, same as single — `defensive_stat`, boost, move). Copy/append or delete a dict to change the count. Attackers can freely mix `def`- and `spd`-hitting moves.
3. **Field** — shared across all attackers.
4. **`COMBINE`** — `"sum"` (default): the attackers hit in the same turn, so their damage is added together. `"each"`: separate threats — the spread minimises the *worst single hit*, and surviving means surviving every attacker's hit on its own (e.g. "live Moonblast and, separately, Kowtow Cleave").
5. **`TUNER`** (optional) — `None`, or `{"priority": "hp"|"def"|"spd", "tolerance": <pp>}` to pick the spread maximising `priority`'s SP among all spreads within `tolerance` of the optimal damage (combined, or worst hit with `COMBINE = "each"`) (priority must be a stat some attacker actually hits, or `"hp"`). Omit `tolerance` to maximise `priority`'s SP among only the spreads that survive the combined damage.
6. **`SURVIVE_ROLLS`** — as in single mode, but over the attackers' *combined* rolls (see below) — or, with `COMBINE = "each"`, over each attacker's rolls separately.
7. **`PRIOR_DAMAGE_PCT`** — as in single mode.
8. **`HITS`** — as in single mode: how many turns every attacker hits. A Sitrus Berry also triggers *between attackers* in the same turn (they hit in list order), even at `HITS = 1`.
9. **`DEFENDER_SET`** and per-attacker **`"set"`** — pasted PKHeX/Showdown sets, as in single mode (the defender keeps only its Atk/SpA/Spe SPs).

Console-only; the full sweep also goes to `outputs/outputs.txt`.

For minimum SP to survive combined damage:

```bash
python3 calc/multi/survive.py
```

Same config, ignoring `BUDGET`/`TUNER`. `SURVIVE_ROLLS` applies to the *combined* damage: every combination of the attackers' rolls is weighed exactly, and the chance of surviving must be at least `SURVIVE_ROLLS`/16. With `COMBINE = "each"` it finds the cheapest spread that survives every attacker's hit separately.

## Full-spread solver

The question it answers: *"I want this Pokémon to outspeed X, OHKO Y, and survive Z — what's the cheapest spread and nature, and how much SP is left?"* Those goals compete for the same 66 SP and the same nature, so tuning one by hand breaks another.

```bash
cp calc/build/config.example.py calc/build/config.py
python3 calc/build/build.py
```

Paste your Pokémon (species/item/ability; leave out the Nature line to try all 25) and a list of `GOALS`, each naming the other Pokémon as a pasted Showdown/PKHeX set:

```python
GOALS = [
    {"outspeed": URSHIFU},
    {"ko": FLUTTER_MANE, "move": "Iron Head"},
    {"survive": KINGAMBIT, "move": "Kowtow Cleave"},
    {"survive": KINGAMBIT, "move": "Kowtow Cleave", "hits": 2, "rolls": 15},  # optional knobs
]
```

Which stat each move uses or hits is detected automatically (Psyshock hits Def, Body Press, ...). The answer prints as a ready-to-paste set, followed by every goal re-checked against the full spread:

```
Garchomp @ Clear Amulet
Ability: Rough Skin
SPs: 12 Atk / 28 Spe
Jolly Nature

Nature:   Jolly  (also works: Naive, Hasty)
SP used:  40 of 66  (26 left to spend)

GOALS
  ok     Outspeed Urshifu-Rapid-Strike  165 vs 163 Speed
  ok     KO Flutter Mane                Iron Head: up to 118.2%, 100.0% to OHKO
  ok     Survive Kingambit              Kowtow Cleave: up to 67.2%, survives 100.0% of rolls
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

Unit tests for the spread engine, plus end-to-end runs of all four scripts against fixed configs compared to `tests/golden/`. After an intentional output change, regenerate with `UPDATE_GOLDEN=1 python3 -m unittest discover tests` and review the diff.
