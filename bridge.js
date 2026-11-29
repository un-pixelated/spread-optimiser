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
  });
}

// @smogon/calc crashes opaquely on an unknown species and silently deals 0
// damage with an unknown move/item/ability, so check every name up front.
function checkName(table, name, label) {
  if (name && !table.get(toID(name))) throw new Error(`unknown ${label} '${name}'`);
}

function handle({ attacker, defender, move, field }) {
  for (const [p, role] of [[attacker, "attacker"], [defender, "defender"]]) {
    checkName(gen.species, p.name, `${role} Pokemon`);
    checkName(gen.items, p.item, `${role} item`);
    checkName(gen.abilities, p.ability, `${role} ability`);
  }
  checkName(gen.moves, move.name, "move");

  const atk = makePokemon(attacker);
  const def = makePokemon(defender);

  const mv = new Move(gen, move.name, {
    isCrit: move.isCrit ?? false,
  });

  const fd = new Field({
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

  const result = calculate(gen, atk, def, mv, fd);
  return {
    rolls: result.damage,
    max: result.range()[1],
    defenderBaseHp: def.species.baseStats.hp,
    // err=false: a 0-damage hit (immunity) must not throw while describing it
    desc: result.fullDesc("%", false),
  };
}

rl.on("line", (line) => {
  line = line.trim();
  if (!line) return;

  let response;
  try {
    response = handle(JSON.parse(line));
  } catch (e) {
    response = { error: e.message };
  }
  process.stdout.write(JSON.stringify(response) + "\n");
});
