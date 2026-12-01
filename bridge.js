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

// Champions (gen 0) unless the request asks for Scarlet/Violet (9): Python
// falls back to SV for a whole run when a name isn't in Champions, since the
// Champions mechanics leave out what isn't in the game (a Choice Band would
// silently do nothing). Each request sets `gen` before it's handled.
const GENS = { 0: Generations.get(0), 9: Generations.get(9) };
let gen = GENS[0];
const readline = require("readline");

// stdout is the response channel -- route any library logging to stderr.
console.log = console.error;

const rl = readline.createInterface({
  input: process.stdin,
  crlfDelay: Infinity,
});

// Level is fixed at 50. Champions reads SP as they are; in SV, SP x 8 = EV
// gives the same level-50 stat.
function makePokemon(p) {
  return new Pokemon(gen, p.name, {
    level: 50,
    nature: p.nature ?? "Hardy",
    item: p.item,
    ability: p.ability,
    status: p.status,
    evs: Object.fromEntries(
      Object.entries(p.sp ?? {}).map(([k, v]) => [
        k,
        gen.num === 0 ? v : v * 8,
      ]),
    ),
    boosts: p.boosts ?? {},
    abilityOn: p.abilityOn ?? false,
    // Protosynthesis/Quark Drive only ever activate when boostedStat is set;
    // "auto" lets Sun / Electric Terrain / Booster Energy trigger them and
    // picks the boosted stat from the Pokemon's actual stats.
    boostedStat: p.boostedStat ?? "auto",
  });
}

// The name tables a request's names are checked against (gen[table]), and how
// each kind of name is described in an error.
const TABLES = {
  species: "Pokémon",
  items: "item",
  abilities: "ability",
  moves: "move",
};

// Thrown for an unknown name; the response tells Python which table to search
// for a "did you mean" suggestion.
class UnknownName extends Error {
  constructor(table, name) {
    super(`unknown ${TABLES[table]} '${name}'`);
    this.unknown = { table, name };
  }
}

// @smogon/calc crashes opaquely on an unknown species and silently deals 0
// damage with an unknown move/item/ability, so check every name up front. It
// also compares item and ability names exactly ("choice band" does nothing),
// so every name is replaced by the table's own spelling.
function canonical(table, name) {
  if (!name) return name;
  const entry = gen[table].get(toID(name));
  if (!entry) throw new UnknownName(table, name);
  return entry.name;
}

// {kind: "names", table} -> every name in one table, for suggestions.
function names({ table }) {
  return { names: Array.from(gen[table], (entry) => entry.name) };
}

// {kind: "champions", names: {table: [name, ...]}} -> the names SV knows but
// Champions doesn't, officially spelled. Names neither knows are left for the
// calc requests to reject with a suggestion.
function champions({ names }) {
  const missing = [];
  for (const [table, list] of Object.entries(names)) {
    for (const name of list) {
      const id = toID(name);
      const sv = GENS[9][table].get(id);
      if (sv && !GENS[0][table].get(id)) missing.push(sv.name);
    }
  }
  return { missing };
}

// result.damage as a list of independent hits, each a list of equally likely
// rolls: a number is one fixed hit, a 16-roll array one hit, a short array
// several fixed hits, and a nested array (e.g. Parental Bond) one list per hit.
function rollDistributions(d) {
  if (typeof d === "number") return [[d]];
  if (typeof d[0] === "number") return d.length >= 16 ? [d] : d.map((x) => [x]);
  return d;
}

// Whether `item` is a Mega Stone of `mon`'s species (base or Mega form).
function ownMegaStone(mon, item) {
  const stone = item?.megaStone;
  return (
    !!stone && (mon.name in stone || Object.values(stone).includes(mon.name))
  );
}

// What optimiser/effects.py needs to know about the defender to apply its
// end-of-turn effects and berry. The rules themselves live there, in Python,
// next to the survival calc that uses them.
function holderFacts(def, field) {
  return {
    types: def.types,
    item: def.item || null,
    ability: def.ability || null,
    status: def.status || null,
    grounded: isGrounded(def, field),
  };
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

// A calc for printing: the names, the damage range and the KO chance (which
// costs several times the calc itself for multi-hit moves).
function describe(result, atk, mv) {
  const [min, max] = result.range();
  return {
    attacker: atk.name,
    move: mv.name,
    min,
    max,
    ko: result.kochance(false).text,
  };
}

// {attacker, defender, move, field, desc, noItem} -> the damage calc. The
// description (see describe()) is only built when `desc` is set: only
// printed rows need it. With `noItem`, the rolls without the defender's item
// come too, for once it's eaten or knocked off.
function damage({ attacker, defender, move, field, desc, noItem }) {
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
  const item = def.item && gen.items.get(toID(def.item));
  const without = noItem
    ? calculate(
        gen,
        atk,
        makePokemon({ ...canonicalPokemon(defender), item: undefined }),
        mv,
        fd,
      )
    : null;
  return {
    rolls: rollDistributions(result.damage),
    max: result.range()[1],
    // a resist berry the calc used to cut this move's first hit: it's eaten
    eatsItem: !!item?.isBerry && result.rawDesc.defenderItem === def.item,
    // Knock Off removes the item when the calc boosts it for having one it can
    // lose (its own list: not active Booster Energy, ...), unless Sticky Hold
    // holds on (Knock Off is still boosted then). Champions boosts it against
    // a Mega Stone too, but a Mega Stone never comes off its own Pokémon.
    knocksOff:
      mv.named("Knock Off") &&
      result.rawDesc.moveBP !== undefined &&
      !def.hasAbility("Sticky Hold") &&
      !ownMegaStone(def, item),
    noItemRolls: without ? rollDistributions(without.damage) : undefined,
    defenderMaxHp: def.maxHP(),
    holder: holderFacts(def, fd),
    // a foe with Unnerve / As One stops the defender eating berries
    unnerve: atk.hasAbility(
      "Unnerve",
      "As One (Glastrier)",
      "As One (Spectrier)",
    ),
    // what report.py prints about this calc: the official names, the damage
    // range and the KO chance. err=false: a 0-damage hit (immunity) must not
    // throw while describing it.
    desc: desc ? describe(result, atk, mv) : undefined,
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
    gen = GENS[request.gen ?? 0];
    const handler = { speed, names, champions }[request.kind] ?? damage;
    response = handler(request);
  } catch (e) {
    response = { error: e.message, unknown: e.unknown };
  }
  process.stdout.write(JSON.stringify(response) + "\n");
});
