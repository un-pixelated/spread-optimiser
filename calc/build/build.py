# Full-spread solver for Pokémon Champions: the cheapest SP spread and nature
# that meets every goal in calc/build/config.py -- outspeed X, KO Y, survive Z
# -- searched across all six stats, the 66-SP cap and every nature.

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.shared import (
    PER_STAT_CAP,
    TOTAL_CAP,
    SHOWDOWN_STATS,
    VALID_NATURES,
    build_field,
    calc_damage,
    calc_hp,
    calc_speed,
    iter_spreads,
    meets_survival,
    nature_modifier,
    NATURE_EFFECTS,
    parse_showdown_set,
    turn_odds,
)

import config

GOAL_KINDS = ("outspeed", "ko", "survive")
SHOWDOWN_NAMES = {stat: name for name, stat in SHOWDOWN_STATS.items()}


def mon(base, nature, sp) -> dict:
    """A bridge Pokemon payload from a parsed set, overriding nature / SP."""
    return {
        "name": base["name"],
        "nature": nature,
        "item": base["item"],
        "ability": base["ability"],
        "sp": sp,
    }


def parse_set(text, where) -> dict:
    parsed = parse_showdown_set(text)
    assert parsed["nature"] is None or parsed["nature"] in VALID_NATURES, (
        f"{where}: {parsed['nature']!r} is not a real nature"
    )
    return parsed


def parse_goal(i, goal, base, field) -> dict:
    """Validate one GOALS entry and probe the stat it depends on (each goal
    depends on exactly one stat group, which is what makes the search fast)."""
    where = f"config.GOALS[{i}]"
    kinds = [k for k in GOAL_KINDS if k in goal]
    assert len(kinds) == 1, f"{where} needs exactly one of {', '.join(GOAL_KINDS)}"
    kind = kinds[0]
    allowed = {kind} if kind == "outspeed" else {kind, "move", "hits", "rolls"}
    unknown = sorted(set(goal) - allowed)
    assert not unknown, f"{where} has unknown keys {unknown} (allowed: {sorted(allowed)})"
    other = parse_set(goal[kind], where)
    g = {"kind": kind, "other": other, "label": f"{kind.capitalize()} {other['name']}"}
    if kind == "ko":
        g["label"] = f"KO {other['name']}"
    if kind == "outspeed":
        g["speed"] = calc_speed(mon(other, other["nature"], other["sp"]), field)
        g["stats"] = ["spe"]
        return g

    assert "move" in goal, f"{where} needs a 'move'"
    g["move"] = {"name": goal["move"], "isCrit": False}
    g["hits"] = goal.get("hits", 1)
    g["rolls"] = goal.get("rolls", 16)
    assert (
        isinstance(g["hits"], int) and 1 <= g["hits"] <= 10
    ), f"{where}['hits'] must be an integer from 1 to 10"
    assert (
        isinstance(g["rolls"], int) and 1 <= g["rolls"] <= 16
    ), f"{where}['rolls'] must be an integer from 1 to 16"

    me = mon(base, None, {})
    if kind == "ko":
        probe = calc_damage(me, mon(other, other["nature"], other["sp"]), g["move"], field)
        stat = probe["offensiveStat"]
        assert not probe["usesTargetAttack"] and stat in ("atk", "spa"), (
            f"{where}: {goal['move']} doesn't scale with your Atk or SpA, so SP "
            "can't buy this KO -- leave this goal out"
        )
        g["stats"] = [stat]
    else:
        probe = calc_damage(mon(other, other["nature"], other["sp"]), me, g["move"], field)
        g["stats"] = ["hp", probe["defensiveStat"]]
    return g


def check(goal, base, nature, sp, field) -> tuple[bool, str]:
    """(met, detail) for one goal against our Pokemon with `nature` / `sp`."""
    me = mon(base, nature, sp)
    other = goal["other"]
    them = mon(other, other["nature"], other["sp"])
    if goal["kind"] == "outspeed":
        mine = calc_speed(me, field)
        return mine > goal["speed"], f"{mine} vs {goal['speed']} Speed"

    move, hits = goal["move"]["name"], goal["hits"]
    if goal["kind"] == "ko":
        result = calc_damage(me, them, goal["move"], field)
        HP = calc_hp(result["defenderBaseHp"], other["sp"].get("hp", 0))
        holder = other
    else:
        result = calc_damage(them, me, goal["move"], field)
        HP = calc_hp(result["defenderBaseHp"], sp.get("hp", 0))
        holder = base
    (surviving, total), _ = turn_odds(
        {"hits": hits, "defender_item": holder["item"]}, result["rolls"], HP, 0, result
    )
    times, each = (f" x{hits}", " each") if hits > 1 else ("", "")
    up_to = f"up to {result['max'] / HP * 100:.1f}%{each}"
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


def min_hp_curve(goals, stat, base, nature, field) -> list[int | None]:
    """For each `stat` SP from 0 to 32, the least HP SP meeting every goal in
    `goals` (all hitting `stat`), or None if even 32 HP can't. Survival only
    improves with more HP or more `stat`, so the least HP never rises as
    `stat` does: one downward sweep finds the whole staircase in ~100 checks
    rather than one per (HP, stat) pair."""
    curve = []
    hp = PER_STAT_CAP
    for value in range(PER_STAT_CAP + 1):
        if not passes(goals, base, nature, {"hp": hp, stat: value}, field):
            curve.append(None)  # only before the first pass, so hp is still 32
            continue
        while hp > 0 and passes(goals, base, nature, {"hp": hp - 1, stat: value}, field):
            hp -= 1
        curve.append(hp)
    return curve


def cheapest(goals, stats, base, nature, field) -> dict | None:
    """The fewest SP in `stats` meeting every goal in `goals` (all of which
    depend only on those stats), or None if the caps can't.

    One stat (Spe / Atk / SpA): the least SP that works. Bulk (HP + Def and/or
    SpD): each defensive stat's goals give a min-HP staircase, and the cheapest
    spread above every staircase is found by walking total SP upward through
    iter_spreads (which owns the 32/66 caps) -- no further calcs needed. Ties
    go to the most HP, like survive.py.
    """
    if stats[0] != "hp":
        for value in range(PER_STAT_CAP + 1):
            if passes(goals, base, nature, {stats[0]: value}, field):
                return {stats[0]: value}
        return None

    hit = stats[1:]
    curves = {
        stat: min_hp_curve(
            [g for g in goals if g["stats"][1] == stat], stat, base, nature, field
        )
        for stat in hit
    }

    def survives(spread):
        return all(
            curves[s][spread[s]] is not None and spread["hp"] >= curves[s][spread[s]]
            for s in hit
        )

    existing = {stat: 0 for stat in stats}
    for total in range(min(PER_STAT_CAP * len(stats), TOTAL_CAP) + 1):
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
    parts = [f"{sp[s]} {SHOWDOWN_NAMES[s]}" for s in SHOWDOWN_STATS.values() if sp.get(s)]
    return "SPs: " + (" / ".join(parts) if parts else "none")


def report_infeasible(groups, results, base, natures, field):
    print()
    print("NO SPREAD MEETS EVERY GOAL")
    reachable = {n: sp for n, sp in results.items() if sp is not None}
    if reachable:
        nature = min(reachable, key=lambda n: sum(reachable[n].values()))
        sp = reachable[nature]
        need = sum(sp.values())
        print(f"  Cheapest: {need} SP with {nature} -- {need - TOTAL_CAP} over the 66 cap")
        print(f"  {sp_line(sp)}")
        return
    # some group can't be met at all: name the goals that are impossible alone
    impossible = [
        g["label"]
        for stats, goals in groups
        for g in goals
        if all(sp is None for sp in solve([(stats, [g])], base, natures, field).values())
    ]
    for label in impossible:
        print(f"  Impossible even at max SP: {label}")
    if not impossible:
        print("  Each goal is possible alone, but not all together within the caps")


if __name__ == "__main__":
    base = parse_set(config.POKEMON, "config.POKEMON")
    # Screens / Helping Hand / Friend Guard would land on whichever side is
    # defending in each calc, which flips between goals, so builds leave them off.
    field = build_field(
        SimpleNamespace(
            GAME_TYPE=config.GAME_TYPE,
            WEATHER=config.WEATHER,
            TERRAIN=config.TERRAIN,
            IS_REFLECT=False,
            IS_LIGHT_SCREEN=False,
            IS_AURORA_VEIL=False,
            IS_HELPING_HAND=False,
            IS_FRIEND_GUARD=False,
        )
    )
    assert config.GOALS, "config.GOALS is empty -- add at least one goal"
    goals = [parse_goal(i, g, base, field) for i, g in enumerate(config.GOALS)]
    natures = [base["nature"]] if base["nature"] else sorted(VALID_NATURES)

    groups = group_goals(goals)
    results = solve(groups, base, natures, field)
    feasible = {
        n: sp
        for n, sp in results.items()
        if sp is not None and sum(sp.values()) <= TOTAL_CAP
    }
    if not feasible:
        report_infeasible(groups, results, base, natures, field)
        sys.exit()

    used = min(sum(sp.values()) for sp in feasible.values())
    winners = sorted(
        (n for n in feasible if sum(feasible[n].values()) == used),
        key=nature_preference(goals),
    )
    nature, sp = winners[0], feasible[winners[0]]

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

    # Verification pass: every goal against the whole spread at once. The
    # per-group search can't see couplings like Protosynthesis boosting the
    # highest stat, so this is what actually reports success.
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
