"""Full-spread solver: the cheapest SP spread and nature that meets every goal
in config/build.py -- outspeed X, KO Y, survive Z -- across all six stats, the
66-SP cap and every nature.

Each goal depends on one stat group (Spe, Atk, SpA, or HP + Def/SpD for all
survive goals together), so each group is solved on its own per nature
modifier, and a final pass re-checks every goal against the whole spread.
"""

from .bridge import calc_damage, calc_speed
from .config import (
    BUILD_SETTINGS,
    _bool,
    _int,
    build_field,
    choose_mechanics,
    item_can_be_lost,
    settings,
)
from .effects import holder
from .errors import CalcError, ConfigError, require
from .rules import (
    NATURE_EFFECTS,
    NATURES,
    PER_STAT_CAP,
    TOTAL_CAP,
    iter_spreads,
    max_total,
    nature_modifier,
)
from .sets import SHOWDOWN_STATS, parse_showdown_set
from .survival import meets_survival, turn_odds

GOAL_KINDS = ("outspeed", "ko", "survive")
SHOWDOWN_NAMES = {stat: name for name, stat in SHOWDOWN_STATS.items()}


def run(cfg: dict):
    """Solve a build config and print the answer."""
    cfg = settings(cfg, BUILD_SETTINGS)
    require(cfg["POKEMON"], "POKEMON is missing", hint="paste your Pokémon's set")
    base = parse_set(cfg["POKEMON"], "POKEMON")
    # Screens / Helping Hand / Friend Guard would land on whichever side is
    # defending in each calc, which flips between goals, so builds leave them off.
    field = build_field(cfg)
    require(
        isinstance(cfg["GOALS"], list | tuple) and cfg["GOALS"],
        "GOALS is empty -- add at least one goal",
        hint='e.g. GOALS = [{"outspeed": HYDREIGON}]',
    )
    _choose_mechanics(base, cfg["GOALS"])
    try:
        calc_speed(mon(base, base["nature"], {}), field)
    except CalcError as e:
        raise ConfigError(f"POKEMON: {e}") from None
    goals = [parse_goal(i, g, base, field) for i, g in enumerate(cfg["GOALS"], 1)]
    natures = [base["nature"]] if base["nature"] else sorted(NATURES)

    groups = group_goals(goals)
    results = solve(groups, base, natures, field)
    feasible = {
        n: sp
        for n, sp in results.items()
        if sp is not None and sum(sp.values()) <= TOTAL_CAP
    }
    if not feasible:
        report_infeasible(groups, results, base, natures, field)
        return

    used = min(sum(sp.values()) for sp in feasible.values())
    winners = sorted(
        (n for n in feasible if sum(feasible[n].values()) == used),
        key=nature_preference(goals),
    )
    nature, sp = winners[0], feasible[winners[0]]
    report_build(base, nature, sp, winners, natures, used)
    report_goals(goals, base, nature, sp, field)


def mon(base, nature, sp) -> dict:
    """A bridge Pokémon payload from a parsed set, overriding nature / SP."""
    return {
        "name": base["name"],
        "nature": nature,
        "item": base["item"],
        "ability": base["ability"],
        "sp": sp,
    }


def parse_set(text, where) -> dict:
    require(isinstance(text, str), f"{where} must be a pasted set (a string)")
    parsed = parse_showdown_set(text, where)
    require(
        parsed["nature"] is None or parsed["nature"] in NATURES,
        f"{where}: {parsed['nature']!r} isn't a nature",
    )
    return parsed


def _choose_mechanics(base, goals):
    """Champions or SV mechanics, from every set and move in the config.
    Malformed goals are skipped here; parse_goal() reports them."""
    mons, moves = [base], []
    for i, goal in enumerate(goals, 1):
        if not isinstance(goal, dict):
            continue
        mons += [parse_set(goal[k], f"goal {i}") for k in GOAL_KINDS if k in goal]
        moves += [goal["move"]] if isinstance(goal.get("move"), str) else []
    choose_mechanics(mons, moves)


def parse_goal(i, goal, base, field) -> dict:
    """Validate one GOALS entry and probe the stat it depends on."""
    where = f"goal {i}"
    require(isinstance(goal, dict), f"{where} must be a dict like {{'outspeed': SET}}")
    kinds = [k for k in GOAL_KINDS if k in goal]
    require(len(kinds) == 1, f"{where} needs exactly one of {', '.join(GOAL_KINDS)}")
    kind = kinds[0]
    allowed = (
        {kind} if kind == "outspeed" else {kind, "move", "hits", "rolls", "seeded"}
    )
    unknown = sorted(set(goal) - allowed)
    require(
        not unknown, f"{where} has unknown keys {unknown} (allowed: {sorted(allowed)})"
    )
    other = parse_set(goal[kind], where)
    label = "KO" if kind == "ko" else kind.capitalize()
    g = {"kind": kind, "other": other, "label": f"{label} {other['name']}"}
    them = mon(other, other["nature"], other["sp"])
    me = mon(base, None, {})
    try:
        if kind == "outspeed":
            g["speed"] = calc_speed(them, field)
            g["stats"] = ["spe"]
            return g

        require("move" in goal, f"{where} needs a 'move'")
        g["move"] = {"name": goal["move"], "isCrit": False}
        g["hits"] = goal.get("hits", 1)
        g["rolls"] = goal.get("rolls", 16)
        g["seeded"] = goal.get("seeded", False)
        _int(g["hits"], 1, 10, f"{where}'s 'hits'")
        _int(g["rolls"], 1, 16, f"{where}'s 'rolls'")
        _bool(g["seeded"], f"{where}'s 'seeded'")
        if g["seeded"]:
            g["label"] += " (seeded)"
        if kind == "ko":
            probe = calc_damage(me, them, g["move"], field)
            stat = probe["offensiveStat"]
            require(
                not probe["usesTargetAttack"] and stat in ("atk", "spa"),
                f"{where}: {goal['move']} doesn't scale with your Atk or SpA, so SP "
                "can't buy this KO -- leave this goal out",
            )
            g["stats"] = [stat]
        else:
            probe = calc_damage(them, me, g["move"], field)
            g["stats"] = ["hp", probe["defensiveStat"]]
        g["track_item"] = item_can_be_lost([probe])
        seeded = "the target" if kind == "ko" else "your Pokémon"
        require(
            not g["seeded"] or "Grass" not in probe["holder"]["types"],
            f"{where} is 'seeded', but {seeded} is a Grass type and can't be seeded",
        )
    except CalcError as e:
        raise ConfigError(f"{where}: {e}") from None
    return g


def check(goal, base, nature, sp, field) -> tuple[bool, str]:
    """(met, detail) for one goal against our Pokémon with `nature` / `sp`."""
    me = mon(base, nature, sp)
    other = goal["other"]
    them = mon(other, other["nature"], other["sp"])
    if goal["kind"] == "outspeed":
        mine = calc_speed(me, field)
        return mine > goal["speed"], f"{mine} vs {goal['speed']} Speed"

    move, hits = goal["move"]["name"], goal["hits"]
    if goal["kind"] == "ko":
        result = calc_damage(me, them, goal["move"], field, no_item=goal["track_item"])
    else:
        result = calc_damage(them, me, goal["move"], field, no_item=goal["track_item"])
    hp = result["defenderMaxHp"]
    defender = holder(result, field, result["unnerve"], goal["seeded"])
    (surviving, total), _ = turn_odds([result], hp, 0, defender, hits)
    times, each = (f" x{hits}", " each") if hits > 1 else ("", "")
    up_to = f"up to {result['max'] / hp * 100:.1f}%{each}"
    if goal["kind"] == "ko":
        kos = total - surviving
        what = "OHKO" if hits == 1 else f"{hits}HKO"
        return (
            meets_survival((kos, total), goal["rolls"]),
            f"{move}{times}: {up_to}, {kos / total * 100:.1f}% to {what}",
        )
    return (
        meets_survival((surviving, total), goal["rolls"]),
        f"{move}{times}: {up_to}, survives {surviving / total * 100:.1f}% of rolls",
    )


def passes(goals, base, nature, sp, field) -> bool:
    return all(check(g, base, nature, sp, field)[0] for g in goals)


def pass_grid(goals, stat, base, nature, field) -> set[tuple[int, int]]:
    """Every (HP SP, `stat` SP) pair, 0-32 each, meeting every goal in `goals`
    (all hitting `stat`). Every pair is checked: with a Sitrus Berry, more HP
    or `stat` can make survival worse (the berry triggers too late), so no
    pair's result follows from another's."""
    values = range(PER_STAT_CAP + 1)
    return {
        (hp, value)
        for hp in values
        for value in values
        if passes(goals, base, nature, {"hp": hp, stat: value}, field)
    }


def cheapest(goals, stats, base, nature, field) -> dict | None:
    """The fewest SP in `stats` meeting every goal in `goals` (all of which
    depend only on those stats), or None if the caps can't.

    One stat (Spe / Atk / SpA): the least SP that works. Bulk (HP + Def and/or
    SpD): each defensive stat's goals give a grid of passing (HP, stat) pairs,
    and the cheapest spread passing every grid is found by walking total SP
    upward through iter_spreads -- no further calcs needed. Ties go to the
    most HP, like survive.
    """
    if stats[0] != "hp":
        for value in range(PER_STAT_CAP + 1):
            if passes(goals, base, nature, {stats[0]: value}, field):
                return {stats[0]: value}
        return None

    hit = stats[1:]
    grids = {
        stat: pass_grid(
            [g for g in goals if g["stats"][1] == stat], stat, base, nature, field
        )
        for stat in hit
    }

    def survives(spread):
        return all((spread["hp"], spread[s]) in grids[s] for s in hit)

    existing = {stat: 0 for stat in stats}
    for total in range(max_total(existing) + 1):
        passing = [s for s, _ in iter_spreads(existing, hit, total) if survives(s)]
        if passing:
            return max(passing, key=lambda s: s["hp"])
    return None


def group_goals(goals) -> list[tuple[list[str], list[dict]]]:
    """[(stats, goals)]: Speed goals, Atk goals, SpA goals, and all survive
    goals together (they share HP, plus Def and/or SpD)."""
    groups = {}
    for g in goals:
        key = "bulk" if g["kind"] == "survive" else g["stats"][0]
        groups.setdefault(key, []).append(g)
    out = []
    for key, members in groups.items():
        if key == "bulk":
            hit = sorted({g["stats"][1] for g in members})
            out.append((["hp", *hit], members))
        else:
            out.append(([key], members))
    return out


def solve(groups, base, natures, field):
    """{nature: {stat: SP} or None}. Each group's answer only depends on how
    the nature modifies that group's stats, so it's computed once per
    modifier combination rather than once per nature."""
    memo = {}
    results = {}
    for nature in natures:
        sp = {}
        for i, (stats, goals) in enumerate(groups):
            key = (i, tuple(nature_modifier(nature, s) for s in stats))
            if key not in memo:
                memo[key] = cheapest(goals, stats, base, nature, field)
            if memo[key] is None:
                sp = None
                break
            sp.update(memo[key])
        results[nature] = sp
    return results


def nature_preference(goals):
    """Sort key among natures needing the same SP: one that lowers a stat no
    goal uses first (e.g. Jolly over Hasty on a physical attacker whose Def
    matters), then one that doesn't lower Def/SpD/Spe -- the stats that most
    often matter beyond these goals -- then alphabetical."""
    used = {s for g in goals for s in g["stats"]}

    def key(nature):
        lowered = NATURE_EFFECTS.get(nature, (None, None))[1]
        return (lowered in used, lowered in ("def", "spd", "spe"), nature)

    return key


def sp_line(sp) -> str:
    parts = [
        f"{sp[s]} {SHOWDOWN_NAMES[s]}" for s in SHOWDOWN_STATS.values() if sp.get(s)
    ]
    return "SPs: " + (" / ".join(parts) if parts else "none")


def report_build(base, nature, sp, winners, natures, used):
    """The answer as a ready-to-paste set, then the nature and SP summary."""
    item = f" @ {base['item']}" if base["item"] else ""
    print()
    print("BEST SPREAD")
    print()
    print(f"{base['name']}{item}")
    if base["ability"]:
        print(f"Ability: {base['ability']}")
    print(sp_line(sp))
    print(f"{nature} Nature")
    print()
    if base["nature"]:
        print(f"Nature:   {nature}  (fixed by POKEMON)")
    elif len(winners) == len(natures):
        print(f"Nature:   {nature}  (any nature works)")
    elif len(winners) > 1:
        print(f"Nature:   {nature}  (also works: {', '.join(winners[1:])})")
    else:
        print(f"Nature:   {nature}")
    print(f"SP used:  {used} of {TOTAL_CAP}  ({TOTAL_CAP - used} left to spend)")


def report_goals(goals, base, nature, sp, field):
    """Re-check every goal against the whole spread. The per-group search
    can't see couplings like Protosynthesis boosting the highest stat, so this
    is what actually reports success."""
    print()
    print("GOALS")
    failed = False
    width = max(len(g["label"]) for g in goals)
    for g in goals:
        ok, detail = check(g, base, nature, sp, field)
        failed |= not ok
        print(f"  {'ok   ' if ok else 'FAILS'}  {g['label']:<{width}}  {detail}")
    if failed:
        print()
        print(
            "A goal fails with the whole spread even though it passed on its own --"
            " usually an ability that depends on the full spread (e.g. Protosynthesis"
            " boosting the highest stat). Adjust that stat by hand."
        )


def report_infeasible(groups, results, base, natures, field):
    print()
    print("NO SPREAD MEETS EVERY GOAL")
    reachable = {n: sp for n, sp in results.items() if sp is not None}
    if reachable:
        nature = min(reachable, key=lambda n: sum(reachable[n].values()))
        sp = reachable[nature]
        need = sum(sp.values())
        print(
            f"  Cheapest: {need} SP with {nature} -- {need - TOTAL_CAP} over the 66 cap"
        )
        print(f"  {sp_line(sp)}")
        return
    # some group can't be met at all: name the goals that are impossible alone
    impossible = [
        g["label"]
        for stats, goals in groups
        for g in goals
        if all(
            sp is None for sp in solve([(stats, [g])], base, natures, field).values()
        )
    ]
    for label in impossible:
        print(f"  Impossible even at max SP: {label}")
    if not impossible:
        print("  Each goal is possible alone, but not all together within the caps")
