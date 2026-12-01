// bridge.js - persistent process, newline-delimited JSON on stdin/stdout
// one request per line in, one response per line out

const {
  calculate,
  Generations,
  Pokemon,
  Move,
  Field,
  toID,
} = require("@smogon/calc");

const {
  isGrounded,
  getFinalSpeed,
} = require("@smogon/calc/dist/mechanics/util");

const gen = Generations.get(9);
const readline = require("readline");

// stdout is the response channel -- route any library logging to stderr.
console.log = console.error;

const rl = readline.createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
});

// SP -> EV is x8; level is fixed at 50 (Champions).
function makePokemon(p) {
  return new Pokemon(gen, p.name, {
    level: 50,
    nature: p.nature ?? "Hardy",
    item: p.item,
    ability: p.ability,
    status: p.status,
    evs: Object.fromEntries(
      Object.entries(p.sp ?? {}).map(([k, v]) => [k, v * 8]),
    ),
    boosts: p.boosts ?? {},
    abilityOn: p.abilityOn ?? false,
    // Protosynthesis/Quark Drive only ever activate when boostedStat is set;
    // "auto" lets Sun / Electric Terrain / Booster Energy trigger them and
    // picks the boosted stat from the Pokemon's actual stats.
    boostedStat: p.boostedStat ?? "auto",
  });
}

// The name tables a request's names are checked against, and how each kind
// of name is described in an error.
const TABLES = {
  species: [gen.species, "Pokémon"],
  items: [gen.items, "item"],
  abilities: [gen.abilities, "ability"],
  moves: [gen.moves, "move"],
};

// Thrown for an unknown name; the response tells Python which table to search
// for a "did you mean" suggestion.
class UnknownName extends Error {
  constructor(table, name) {
    super(`unknown ${TABLES[table][1]} '${name}'`);
    this.unknown = { table, name };
  }
}

// @smogon/calc crashes opaquely on an unknown species and silently deals 0
// damage with an unknown move/item/ability, so check every name up front. It
// also compares item and ability names exactly ("choice band" does nothing),
// so every name is replaced by the table's own spelling.
function canonical(table, name) {
  if (!name) return name;
  const entry = TABLES[table][0].get(toID(name));
  if (!entry) throw new UnknownName(table, name);
  return entry.name;
}

// {kind: "names", table} -> every name in one table, for suggestions.
function names({ table }) {
  return { names: Array.from(TABLES[table][0], (entry) => entry.name) };
}

// result.damage as a list of independent hits, each a list of equally likely
// rolls: a number is one fixed hit, a 16-roll array one hit, a short array
// several fixed hits, and a nested array (e.g. Parental Bond) one list per hit.
function rollDistributions(d) {
  if (typeof d === "number") return [[d]];
  if (typeof d[0] === "number") return d.length >= 16 ? [d] : d.map((x) => [x]);
  return d;
}

// The defender's HP changes at each end of turn (healing positive), for
// HITS > 1, in game order: sand, Grassy Terrain, Leftovers / Black Sludge,
// then poison / burn. They apply one at a time on the Python side, since the
// defender can faint, hit full HP or eat its Sitrus Berry between them.
// Mirrors the common cases of @smogon/calc's getEndOfTurn (src/desc.ts), which
// isn't exported. Toxic escalates each turn, so it's only flagged here and
// applied per turn (last) on the Python side.
function endOfTurn(def, field) {
  const hp = def.maxHP();
  const eot = [];
  const effects = [];
  const add = (change, effect) => {
    eot.push(change);
    effects.push(effect);
  };
  if (
    field.hasWeather("Sand") &&
    !def.hasType("Rock", "Ground", "Steel") &&
    !def.hasAbility(
      "Magic Guard",
      "Overcoat",
      "Sand Force",
      "Sand Rush",
      "Sand Veil",
    ) &&
    !def.hasItem("Safety Goggles")
  ) {
    add(-Math.floor(hp / 16), "sandstorm");
  }
  if (field.hasTerrain("Grassy") && isGrounded(def, field)) {
    add(Math.floor(hp / 16), "Grassy Terrain");
  }
  if (def.hasItem("Leftovers")) {
    add(Math.floor(hp / 16), "Leftovers");
  } else if (def.hasItem("Black Sludge")) {
    if (def.hasType("Poison")) {
      add(Math.floor(hp / 16), "Black Sludge");
    } else if (!def.hasAbility("Magic Guard", "Klutz")) {
      add(-Math.floor(hp / 8), "Black Sludge");
    }
  }
  const toxic =
    def.hasStatus("tox") && !def.hasAbility("Magic Guard", "Poison Heal");
  if (def.hasStatus("psn", "tox") && def.hasAbility("Poison Heal")) {
    add(Math.floor(hp / 8), "Poison Heal");
  } else if (def.hasStatus("psn") && !def.hasAbility("Magic Guard")) {
    add(-Math.floor(hp / 8), "poison");
  } else if (toxic) {
    effects.push("toxic");
  } else if (def.hasStatus("brn") && !def.hasAbility("Magic Guard")) {
    add(-Math.floor(hp / (def.hasAbility("Heatproof") ? 32 : 16)), "burn");
  }
  return { eot, eotEffects: effects, toxic };
}

// A request's Pokemon with its names checked and officially spelled.
function canonicalPokemon(p) {
  return {
    ...p,
    name: canonical("species", p.name),
    item: canonical("items", p.item),
    ability: canonical("abilities", p.ability),
  };
}

function makeField(field) {
  return new Field({
    gameType: field?.gameType ?? "Singles",
    weather: field?.weather,
    terrain: field?.terrain,
    defenderSide: {
      isReflect: field?.isReflect ?? false,
      isLightScreen: field?.isLightScreen ?? false,
      isAuroraVeil: field?.isAuroraVeil ?? false,
      isFriendGuard: field?.isFriendGuard ?? false,
    },
    attackerSide: {
      isHelpingHand: field?.isHelpingHand ?? false,
    },
  });
}

// {kind: "speed", pokemon, field} -> the Pokemon's final in-battle Speed
// (nature, SP, item, ability, weather/terrain all applied).
function speed({ pokemon, field }) {
  const mon = makePokemon(canonicalPokemon(pokemon));
  const fd = makeField(field);
  return { speed: getFinalSpeed(gen, mon, fd, fd.attackerSide) };
}

// {attacker, defender, move, field, desc} -> the damage calc. The description
// (with its KO chance) is only built when `desc` is set: for multi-hit moves it
// costs several times the calc itself, and only printed rows need it.
function damage({ attacker, defender, move, field, desc }) {
  const atk = makePokemon(canonicalPokemon(attacker));
  const def = makePokemon(canonicalPokemon(defender));

  const mv = new Move(gen, canonical("moves", move.name), {
    isCrit: move.isCrit ?? false,
  });

  const fd = makeField(field);
  const result = calculate(gen, atk, def, mv, fd);
  // result.move is the calc's own copy, whose category it may have changed:
  // Photon Geyser turns physical when Atk is higher. (Shell Side Arm also
  // depends on the defender's spread, so it's only right for the probe's.)
  const used = result.move;
  const special = used.category === "Special";
  return {
    rolls: rollDistributions(result.damage),
    max: result.range()[1],
    defenderBaseHp: def.species.baseStats.hp,
    sitrus: def.hasItem("Sitrus Berry"),
    // err=false: a 0-damage hit (immunity) must not throw while describing it
    desc: desc ? result.fullDesc("%", false) : undefined,
    ...endOfTurn(def, fd),
    // which of the attacker's / defender's stats the move uses (Body Press,
    // Psyshock...); Foul Play-style moves use the *target's* attacking stat
    offensiveStat: used.overrideOffensiveStat ?? (special ? "spa" : "atk"),
    defensiveStat: used.overrideDefensiveStat ?? (special ? "spd" : "def"),
    usesTargetAttack: used.overrideOffensivePokemon === "target",
  };
}

rl.on("line", (line) => {
  line = line.trim();
  if (!line) return;

  let response;
  try {
    const request = JSON.parse(line);
    const handler = { speed, names }[request.kind] ?? damage;
    response = handler(request);
  } catch (e) {
    response = { error: e.message, unknown: e.unknown };
  }
  process.stdout.write(JSON.stringify(response) + "\n");
});
