"""The defensive search: the HP / Def / SpD spread that takes the least damage
from 1-4 attackers, the fewest SP that survive, and the best spread at every
SP total.

Every row the search scores comes from evaluate(): the spread, each attack's
calc, the damage fraction being minimised (`pct`) and the exact survival odds.
"""

from dataclasses import dataclass, replace
from fractions import Fraction

from .bridge import calc_damage
from .config import Job
from .effects import berry, holder
from .rules import TOTAL_CAP, iter_spreads
from .survival import meets_survival, prior_damage, turn_max, turn_odds

# The defender never attacks here, so the only natures worth trying raise Def
# or SpD at the cost of an attacking stat, or change nothing. (Lax / Gentle
# lower the other defensive stat, so they can at best tie Bold / Calm.)
NATURE_CANDIDATES = ["Bold", "Calm", "Serious"]

# The most hits a printed row's count of hits lived goes up to.
MOST_HITS = 10


def evaluate(job: Job, nature, spread, deltas, desc=False) -> dict:
    """Every attacker's calc against one spread, scored. With COMBINE = "sum"
    the attackers hit in one turn, in config order (which decides when the
    berry triggers); with "each", surviving means surviving the worst hit.
    A foe's Unnerve stops the berry: any attacker's in "sum" (they're all on
    the field), each attacker's own in "each". Each attack's `desc` is None
    unless `desc` is set (see describe()), which also counts the hits it
    lives (`lives`, up to MOST_HITS) and what came into play over them."""
    results = []
    for a in job.attackers:
        defender = {
            **job.defender,
            "nature": nature,
            "sp": {**job.fixed_sp, **spread},
            "boosts": {a.defensive_stat: a.defender_boost},
        }
        results.append(
            calc_damage(a.pokemon, defender, a.move, job.field, desc, job.track_item)
        )

    first = results[0]  # end-of-turn effects and berry are the defender's own
    hp = first["defenderMaxHp"]
    chip = prior_damage(hp, job.prior_damage_pct)

    def defender(unnerved):
        return holder(first, job.field, unnerved, job.seeded)

    def odds(turn, unnerved, hits):
        return turn_odds(turn, hp, chip, defender(unnerved), hits)

    if job.combine == "each":
        damages = [r["max"] for r in results]
        damage = max(damages)

        def survival(hits):
            return min(
                (odds([r], r["unnerve"], hits) for r in results),
                key=lambda o: Fraction(*o[0]),
            )

    else:
        # a resist berry only cuts the first hit it weakens this turn
        unnerved = any(r["unnerve"] for r in results)
        damages = turn_max(results, berry(defender(unnerved), hp))
        damage = sum(damages)

        def survival(hits):
            return odds(results, unnerved, hits)

    survives, effects = survival(job.hits)
    row = {
        "spread": spread,
        "deltas": deltas,
        "HP": hp,
        "chip": chip,
        "damage": damage,
        "pct": damage / hp,
        "attacks": [
            {"damage": d, "desc": r.get("desc")}
            for d, r in zip(damages, results, strict=True)
        ],
        "odds": survives,
        "effects": effects,
    }
    if desc:  # printed rows only: how many hits (turns) it lives
        lives = 0
        while lives < MOST_HITS and meets_survival(
            survival(lives + 1)[0], job.survive_rolls
        ):
            lives += 1
        row["lives"] = lives
        row["lives_effects"] = survival(lives)[1] if lives else []
    return row


def rows_at(job: Job, nature, total) -> list[dict]:
    """Every valid spread adding exactly `total` SP, evaluated."""
    spreads = iter_spreads(job.existing, job.stats, total, job.fixed)
    return [evaluate(job, nature, spread, deltas) for spread, deltas in spreads]


def describe(job: Job, nature, row) -> dict:
    """`row` with each attack's calc description filled in, for printing.
    Updated in place, so `row is optimal` checks still hold."""
    if row is not None:
        described = evaluate(job, nature, row["spread"], row["deltas"], desc=True)
        for key in ["attacks", "lives", "lives_effects"]:
            row[key] = described[key]
    return row


def optimise(job: Job, nature) -> list[dict]:
    """Every spread spending the budget (or all the SP that fit)."""
    return rows_at(job, nature, min(job.budget, job.max_total))


def best(rows) -> dict:
    """The lowest-damage row; the first of any tie."""
    return min(rows, key=lambda row: row["pct"])


def survive(job: Job, nature) -> tuple[dict, bool, list[dict]]:
    """(row, survives, explored): the fewest SP that meet SURVIVE_ROLLS, tie
    broken to the most HP (it helps against any threat) -- or, if nothing
    does, the lowest-damage spread seen. `explored` is every row tried."""
    explored = []
    for total in range(job.max_total + 1):
        rows = rows_at(job, nature, total)
        explored += rows
        survivors = [r for r in rows if meets_survival(r["odds"], job.survive_rolls)]
        if survivors:
            return max(survivors, key=lambda r: r["spread"]["hp"]), True, explored
    return best(explored), False, explored


def frontier(job: Job, nature) -> list[tuple[int, dict]]:
    """[(total, row)]: the best spread at every total SP added -- most likely
    to survive first, so its milestones agree with survive(), then least
    damage."""

    def key(row):
        return -Fraction(*row["odds"]), row["pct"]

    return [
        (total, min(rows_at(job, nature, total), key=key))
        for total in range(job.max_total + 1)
    ]


def tune(rows, optimal, job: Job) -> dict | None:
    """The spread with the most SP in TUNER's priority stat (then the other
    tracked stats, HP first) among those within `tolerance` points of
    `optimal` -- or, with no tolerance, among those that survive."""
    tolerance = job.tuner.get("tolerance")
    if tolerance is None:
        candidates = [r for r in rows if meets_survival(r["odds"], job.survive_rolls)]
    else:
        threshold = optimal["pct"] * 100 + tolerance
        candidates = [r for r in rows if r["pct"] * 100 <= threshold]
    priority = job.tuner["priority"]
    order = [priority, *(s for s in ["hp", *job.stats] if s != priority)]
    return max(
        candidates,
        key=lambda r: tuple(r["spread"][stat] for stat in order),
        default=None,
    )


@dataclass
class Run:
    """One nature's answer, for report.py to print."""

    nature: str
    note: str | None  # why this nature, when it was auto-picked
    primary: bool  # its rows go to the sweep log
    rows: list[dict]  # every row searched
    row: dict  # the answer: the optimal spread, or survive's pick
    tuned: dict | None = None  # optimise with TUNER: its pick (None: none fits)
    survives: bool = True  # survive: whether `row` meets SURVIVE_ROLLS


@dataclass
class Frontier:
    """frontier()'s points plus where survival first becomes possible, meets
    SURVIVE_ROLLS and becomes certain (None: never), and the average damage
    each SP past the survival point still saves (None if there's none)."""

    nature: str
    note: str | None
    points: list[tuple[int, dict]]
    possible: int | None
    meets: int | None
    certain: int | None
    per_sp: float | None


def optimise_runs(job: Job) -> list[Run]:
    """The optimal spread per nature to print, with TUNER's pick."""

    def score(rows):
        return best(rows)["pct"]

    runs = []
    for nature, note, primary, rows in _runs(job, optimise, score, "least damage"):
        optimal = describe(job, nature, best(rows))
        run = Run(nature, note, primary, rows, optimal)
        if job.tuner:
            run.tuned = describe(job, nature, tune(rows, optimal, job))
        runs.append(run)
    return runs


def survive_runs(job: Job) -> list[Run]:
    """The fewest SP that survive, per nature to print."""

    def score(result):
        row, survives, _ = result
        return (0, sum(row["deltas"].values())) if survives else (1, row["pct"])

    return [
        Run(nature, note, primary, explored, describe(job, nature, row), None, ok)
        for nature, note, primary, (row, ok, explored) in _runs(
            job, survive, score, "fewest SP"
        )
    ]


def frontier_run(job: Job) -> Frontier:
    """The frontier for the given nature, or the one taking the least damage
    at full investment."""
    if job.nature:
        nature, note = job.nature, None
    else:
        # one full-investment sweep per candidate, not a whole frontier each
        full = replace(job, budget=TOTAL_CAP)
        nature = min(NATURE_CANDIDATES, key=lambda n: best(optimise(full, n))["pct"])
        note = "auto-picked: least damage at full investment"
    points = frontier(job, nature)

    def first(test):
        return next((total for total, row in points if test(row)), None)

    meets = first(lambda r: meets_survival(r["odds"], job.survive_rolls))
    last = points[-1][0]
    per_sp = None
    if meets is not None and meets < last:
        by_total = dict(points)
        per_sp = (by_total[meets]["pct"] - by_total[last]["pct"]) / (last - meets)
    return Frontier(
        nature,
        note,
        points,
        possible=first(lambda r: r["odds"][0] > 0),
        meets=meets,
        certain=first(lambda r: r["odds"][0] == r["odds"][1]),
        per_sp=per_sp,
    )


def _runs(job, search, score, reason):
    """[(nature, header note, primary, search result)] to print. An explicit
    nature runs alone; None runs every candidate and keeps the lowest
    score(result), plus the neutral Serious run for comparison. Only the
    primary run writes the sweep log."""
    if job.nature:
        return [(job.nature, None, True, search(job, job.nature))]
    results = {n: search(job, n) for n in NATURE_CANDIDATES}
    winner = min(NATURE_CANDIDATES, key=lambda n: score(results[n]))
    note = f"auto-picked: {reason} of Bold / Calm / Serious"
    runs = [(winner, note, True, results[winner])]
    if winner != "Serious":
        runs.append(("Serious", "neutral, for comparison", False, results["Serious"]))
    return runs
